"""Step 6 (island exp2_rel_lowvol): fast calm/flow allocator, fresh monthly rotation.

Runtime
-------
Step 5's feature engine computed every rolling statistic for all ~1,000 dates even
though the book only rebalances ~48 times; the sandbox periodically killed it at
its CPU limit.  This rewrite evaluates every rolling feature **only on the
rebalance dates** (48 slices of 60-250 rows), so runtime drops to a couple of
seconds and the allocator is deterministic.

Content
-------
Same two ideas as step 5, now explicit:
* relative low-volatility: `vol_20d` rank inside the liquid pool (never an
  absolute cutoff), used as a ranking term and never as a hard dormancy gate;
* NSE delivery flow: delivery-money z vs its own 60d norm, delivery-%
  expansion and CLV-signed delivery balance (delivered blocks absorbed on
  up-closes) as the broad, many-small-edges alpha.

`sticky` can be switched off so the monthly rebalance always buys the current
top-N accumulators instead of holding stale names.
"""

import numpy as np
import polars as pl

_ANN = 252.0


def _f(params, key, default):
    return float(params.get(key, default))


def _i(params, key, default, minimum=1):
    value = int(params.get(key, default))
    if value < minimum:
        raise ValueError(f"{key} must be >= {minimum}, got {value}")
    return value


def _dense(panel, dates, isins, columns):
    date_idx = pl.DataFrame({"trade_date": dates}).with_row_index("_di")
    isin_idx = pl.DataFrame({"isin": isins}).with_row_index("_ni")
    joined = (
        panel.select(["trade_date", "isin", *columns])
        .join(date_idx, on="trade_date", how="inner")
        .join(isin_idx, on="isin", how="inner")
    )
    rows = joined["_di"].to_numpy().astype(np.int64, copy=False)
    cols = joined["_ni"].to_numpy().astype(np.int64, copy=False)
    shape = (dates.len(), isins.len())
    out = {}
    for name in columns:
        arr = np.full(shape, np.nan, dtype=np.float64)
        arr[rows, cols] = joined[name].cast(pl.Float64).to_numpy()
        out[name] = arr
    return out


def _rank01(values):
    n = values.size
    if n == 0:
        return values
    order = np.argsort(values, kind="stable")
    ranks = np.empty(n, dtype=np.float64)
    ranks[order] = np.arange(n, dtype=np.float64) / max(n - 1, 1)
    return ranks


def _win(mat, t, window):
    return mat[max(0, t - window + 1) : t + 1]


def _mean_at(mat, t, window, min_frac=0.9):
    block = _win(mat, t, window)
    with np.errstate(invalid="ignore"):
        cnt = np.sum(np.isfinite(block), axis=0)
        tot = np.nansum(block, axis=0)
        mean = np.where(cnt >= max(3, int(window * min_frac)), tot / np.maximum(cnt, 1), np.nan)
    return mean


def _mean_std_at(mat, t, window):
    block = _win(mat, t, window)
    with np.errstate(invalid="ignore"), np.testing.suppress_warnings() as sup:
        sup.filter(RuntimeWarning)
        mean = np.nanmean(block, axis=0)
        std = np.nanstd(block, axis=0)
    cnt = np.sum(np.isfinite(block), axis=0)
    ok = cnt >= max(5, window // 2)
    mean = np.where(ok, mean, np.nan)
    std = np.where(ok, std, np.nan)
    return mean, std


def generate_signals(panel, params):
    pool = _i(params, "pool", 400, minimum=20)
    hold_n = _i(params, "hold_n", 12, minimum=5)
    vol_q = _f(params, "vol_quantile", 0.60)
    calm_filter = int(params.get("calm_filter", 1))
    sticky = int(params.get("sticky", 0))
    w_cap = _f(params, "weight_cap", 0.10)
    min_adv = _f(params, "min_adv_inr", 5.0e7)
    max_spread = _f(params, "max_spread_bps", 300.0)
    adv_lo = _f(params, "adv_pct_lo", 0.30)
    adv_hi = _f(params, "adv_pct_hi", 0.95)
    spread_pct_hi = _f(params, "spread_pct_hi", 9.0)
    min_history = _i(params, "min_history_bars", 130, minimum=60)
    z_win = _i(params, "z_window", 60, minimum=20)
    flow_win = _i(params, "flow_window", 20, minimum=5)
    w_money = _f(params, "w_money", 0.34)
    w_dp = _f(params, "w_dp", 0.20)
    w_flow = _f(params, "w_flow", 0.24)
    w_tight = _f(params, "w_tight", 0.12)
    w_lv = _f(params, "w_lowvol", 0.10)
    w_mom = _f(params, "w_mom", 0.0)
    mom_leg = _i(params, "mom_leg", 120, minimum=40)
    ma_leg = _i(params, "ma_leg", 100, minimum=40)
    min_money_z = _f(params, "min_money_z", 0.0)
    min_dp_rel = _f(params, "min_dp_rel", -9.0)
    max_ov_z = _f(params, "max_ov_z", 2.5)
    target_vol = _f(params, "target_vol", 0.16)
    gross_min = _f(params, "gross_min", 0.70)
    cov_window = _i(params, "cov_window", 90, minimum=40)
    vol_floor = _f(params, "vol_floor", 0.006)
    profit_cap = _f(params, "profit_cap", 0.0)
    cooldown = _i(params, "cooldown_days", 30, minimum=0)
    reb_freq = str(params.get("rebalance_freq", "M"))

    frame = panel
    float_cols = [name for name, dt in frame.schema.items() if dt.is_float()]
    if float_cols:
        frame = frame.with_columns([pl.col(c).fill_nan(None) for c in float_cols])
    frame = frame.sort(["isin", "trade_date"])

    dates = frame.select(pl.col("trade_date").unique().sort())["trade_date"]
    isins = frame.select(pl.col("isin").unique().sort())["isin"]
    date_list = dates.to_list()
    isin_list = isins.to_list()

    mats = _dense(
        frame,
        dates,
        isins,
        [
            "adj_close",
            "adj_high",
            "adj_low",
            "tradable_mask",
            "limit_lock_mask",
            "adv_20d_inr",
            "vol_20d",
            "spread_proxy_bps",
            "deliv_qty",
            "deliv_per",
            "volume",
        ],
    )
    close = mats["adj_close"]
    tradable = np.nan_to_num(mats["tradable_mask"], nan=0.0) > 0.5
    locked = np.nan_to_num(mats["limit_lock_mask"], nan=0.0) > 0.5
    adv = mats["adv_20d_inr"]
    vol20 = mats["vol_20d"]
    spread = mats["spread_proxy_bps"]
    deliv_qty = mats["deliv_qty"]
    deliv_per = mats["deliv_per"]
    volume = mats["volume"]
    t_count, n_count = close.shape

    dm = deliv_qty * close
    dm = np.where(np.isfinite(dm) & (dm > 1.0) & np.isfinite(volume) & (volume > 0.0), dm, np.nan)
    log_dm = np.log(dm)

    med = np.nanmedian(deliv_per)
    dp = deliv_per / (100.0 if (np.isfinite(med) and med > 1.5) else 1.0)
    dp = np.clip(dp, 0.0, 1.0)
    dp = np.where(np.isfinite(volume) & (volume > 0.0) & np.isfinite(deliv_qty) & (deliv_qty > 0.0), dp, np.nan)

    rng = mats["adj_high"] - mats["adj_low"]
    with np.errstate(invalid="ignore", divide="ignore"):
        clv = np.where(rng > 1e-9, (close - mats["adj_low"]) / rng, 0.5)
    clv = np.clip(clv, 0.0, 1.0)
    signed = np.where(np.isfinite(dm), dm * (2.0 * clv - 1.0), np.nan)

    hist_count = np.cumsum(np.isfinite(close).astype(np.float64), axis=0)

    comp = []
    last_key = None
    for idx, day in enumerate(date_list):
        if reb_freq == "W":
            key = day.isocalendar()[:2]
        elif reb_freq == "2W":
            key = (day.isocalendar()[0], (day.isocalendar()[1] - 1) // 2)
        else:
            key = (day.year, day.month)
        if key != last_key:
            comp.append(idx)
            last_key = key
    warmup = max(ma_leg, mom_leg, z_win, flow_win) + 10
    comp = [idx for idx in comp if idx >= warmup]

    rows = []
    held = []
    entry_px = {}
    cooldown_until = {}

    for ridx in comp:
        # ---- rolling features evaluated only on rebalance dates ----
        dm_mean, dm_std = _mean_std_at(log_dm, ridx, z_win)
        with np.errstate(invalid="ignore", divide="ignore"):
            money_z = np.clip((log_dm[ridx] - dm_mean) / (dm_std + 1e-4), -4.0, 4.0)

        dp_mean = _mean_at(dp, ridx, z_win, min_frac=0.5)
        with np.errstate(invalid="ignore", divide="ignore"):
            dp_rel = np.clip(dp[ridx] / (dp_mean + 1e-4) - 1.0, -1.0, 3.0)

        with np.errstate(invalid="ignore", divide="ignore"):
            ov_now = close[ridx] / close[ridx - 10] - 1.0
        ov_hist = close[10 : ridx + 1, :] / close[0 : ridx + 1 - 10, :] - 1.0
        ov_mean, ov_std = _mean_std_at(ov_hist, ov_hist.shape[0] - 1, z_win)
        with np.errstate(invalid="ignore", divide="ignore"):
            ov_z = np.clip((ov_now - ov_mean) / (ov_std + 1e-4), -4.0, 4.0)

        s_blk = signed[max(0, ridx - flow_win + 1) : ridx + 1, :]
        d_blk = dm[max(0, ridx - flow_win + 1) : ridx + 1, :]
        s_sum = np.nansum(s_blk, axis=0)
        d_sum = np.nansum(d_blk, axis=0)
        with np.errstate(invalid="ignore", divide="ignore"):
            flow_bal = np.where(d_sum > 1e9, np.clip(s_sum / (d_sum + 1.0), -1.0, 1.0), np.nan)

        sma = _mean_at(close, ridx, ma_leg, min_frac=0.9)
        with np.errstate(invalid="ignore", divide="ignore"):
            mom = close[ridx] / close[ridx - mom_leg] - 1.0

        ok = (
            tradable[ridx]
            & ~locked[ridx]
            & np.isfinite(adv[ridx])
            & (adv[ridx] >= min_adv)
            & np.isfinite(vol20[ridx])
            & (vol20[ridx] > 0.0)
            & np.isfinite(close[ridx])
            & (close[ridx] > 0.0)
            & np.isfinite(money_z)
            & (hist_count[ridx] >= min_history)
        )
        sp = spread[ridx]
        ok &= ~np.isfinite(sp) | (sp <= max_spread)
        cand = np.flatnonzero(ok)
        if cand.size < max(hold_n, 8):
            continue

        adv_rank_all = _rank01(adv[ridx][cand])
        band = (adv_rank_all >= adv_lo) & (adv_rank_all <= adv_hi)
        if spread_pct_hi < 9.0:
            sp_all = np.where(np.isfinite(spread[ridx][cand]), spread[ridx][cand], 1e9)
            band = band & (_rank01(sp_all) <= spread_pct_hi)
        banded = cand[band]
        if banded.size >= max(hold_n, 8):
            cand = banded
        order = np.argsort(-adv[ridx][cand], kind="stable")
        cand = cand[order[:pool]]
        if cand.size < 8:
            continue

        if calm_filter:
            vol_rank = _rank01(vol20[ridx][cand])
            calm = cand[vol_rank <= vol_q]
            if calm.size < hold_n:
                calm = cand[np.argsort(vol_rank, kind="stable")[:hold_n]]
        else:
            calm = cand
        if calm.size < 5:
            continue

        mz = money_z[calm]
        dpr = np.where(np.isfinite(dp_rel[calm]), dp_rel[calm], 0.0)
        mom_v = np.where(np.isfinite(mom[calm]), mom[calm], -9.9)
        fb = np.where(np.isfinite(flow_bal[calm]), flow_bal[calm], 0.0)
        lv_v = _rank01(-vol20[ridx][calm])
        sp_v = np.where(np.isfinite(spread[ridx][calm]), spread[ridx][calm], 1e9)
        tight_v = _rank01(-sp_v)

        gate = (mz >= min_money_z) & (np.where(np.isfinite(ov_z[calm]), ov_z[calm], 0.0) <= max_ov_z)
        gate &= dpr >= min_dp_rel
        ungated = calm[gate]
        if ungated.size >= max(6, int(hold_n * 0.5)):
            calm = ungated
            mz = money_z[calm]
            dpr = np.where(np.isfinite(dp_rel[calm]), dp_rel[calm], 0.0)
            mom_v = np.where(np.isfinite(mom[calm]), mom[calm], -9.9)
            fb = np.where(np.isfinite(flow_bal[calm]), flow_bal[calm], 0.0)
            lv_v = _rank01(-vol20[ridx][calm])
            sp_v = np.where(np.isfinite(spread[ridx][calm]), spread[ridx][calm], 1e9)
            tight_v = _rank01(-sp_v)

        score = (
            w_money * _rank01(mz)
            + w_dp * _rank01(dpr)
            + w_flow * _rank01(fb)
            + w_lv * lv_v
            + w_mom * _rank01(mom_v)
            + w_tight * tight_v
        )
        ranked = calm[np.argsort(-score, kind="stable")]

        # Profit harvest on existing names (optional).
        keep_held = []
        if sticky:
            calm_set = set(int(p) for p in calm)
            for pos in held:
                p = int(pos)
                if p not in calm_set:
                    entry_px.pop(p, None)
                    continue
                ref = entry_px.get(p)
                px = close[ridx, p]
                gain = (px / ref - 1.0) if (ref and np.isfinite(px)) else 0.0
                if profit_cap > 0 and gain >= profit_cap:
                    entry_px.pop(p, None)
                    cooldown_until[p] = ridx + cooldown
                    continue
                keep_held.append(p)

        target = list(keep_held[:hold_n])
        for pos in ranked:
            if len(target) >= hold_n:
                break
            p = int(pos)
            if p in target:
                continue
            if cooldown_until.get(p, -1) > ridx:
                continue
            target.append(p)
        held = target
        if len(target) < max(6, int(hold_n * 0.6)):
            continue

        sel = np.array(sorted(target), dtype=np.int64)
        for p in sel:
            if int(p) not in entry_px:
                pxi = close[ridx, int(p)]
                if np.isfinite(pxi) and pxi > 0:
                    entry_px[int(p)] = float(pxi)

        inv = 1.0 / np.maximum(vol20[ridx][sel], vol_floor)
        w = inv / inv.sum()
        ma_row = sma[sel]
        above_sel = np.isfinite(ma_row) & (close[ridx][sel] > ma_row)
        w = w * np.where(above_sel, 1.0, 0.85)
        w = w / w.sum()
        w = np.minimum(w, max(w_cap, 1.0 / float(sel.size)))
        w = w / w.sum()

        lo2 = max(0, ridx - cov_window + 1)
        blk = close[lo2 + 1 : ridx + 1, :][:, sel] / close[lo2:ridx, :][:, sel] - 1.0
        blk = np.where(np.isfinite(blk), blk, 0.0)
        if blk.shape[0] >= 30 and blk.shape[1] >= 2:
            cov = np.atleast_2d(np.cov(blk, rowvar=False, ddof=1))
            port_vol = float(np.sqrt(max(float(w @ cov @ w), 1e-12) * _ANN))
            gross = float(np.clip(target_vol / max(port_vol, 1e-6), gross_min, 1.0))
        else:
            gross = 1.0

        day = date_list[ridx]
        for p, wi in zip(sel, w):
            weight = float(wi * gross)
            if weight > 1e-5:
                rows.append((day, isin_list[int(p)], weight))

    if not rows:
        return pl.DataFrame(
            {
                "trade_date": pl.Series([], dtype=pl.Date),
                "isin": pl.Series([], dtype=pl.String),
                "signal": pl.Series([], dtype=pl.Float64),
            }
        )
    return pl.DataFrame(
        {
            "trade_date": [r[0] for r in rows],
            "isin": [r[1] for r in rows],
            "signal": [r[2] for r in rows],
        },
        schema={"trade_date": pl.Date, "isin": pl.String, "signal": pl.Float64},
    )
