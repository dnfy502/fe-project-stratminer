"""Step 5 (island exp2_rel_lowvol): calm accumulation - relative low-vol x delivery flow.

Diagnosis
---------
Eleven price-only trials showed a hard structural fact on this sample: a
long-only book selected on trailing price statistics earns its P&L from a tiny
set of re-rated names.  Even with a 25% profit harvest the best book
(`rlv_vol30_pc25`) had **79% of P&L in the best 5% of trades** (trimmed Sharpe
0.28); restricting trailing momentum made concentration *worse* (94%), and a
weekly 8%-harvest rotation produced removed-share 2.3x.  The trimmed-Sharpe gate
is therefore telling us the calm-price book has no broad per-trade edge.

This step keeps the charter's low-volatility core but adds the one *flow*
variable in the panel that generates many small, similarly-sized edges: NSE
**delivery volume**.  Delivery quantity is the part of the traded volume that
was actually taken for delivery; a name whose delivered block value is rising
versus its own 60-day norm while trading calmly is being accumulated, not
churned.  Ranking calm names by that accumulation signal spreads the P&L over
many names/months instead of a few multibaggers.

Construction
------------
* pool: liquid EQ names (ADV >= Rs 5 cr, spread proxy <= 150bps)
* calm half: `vol_20d` rank <= 0.50 inside the pool (relative, never absolute)
* mild accumulation filter: delivery money z >= 0, 10d overextension z <= 2.5
* score: 0.40 delivery-money z + 0.15 delivery-% expansion + 0.30 low-vol rank
  + 0.15 120d drift, 20 inverse-vol names capped at 7.5%
* monthly rebalance, sticky holdings, `--rebalance-deadband 0.01`
* gross = clip(16% / trailing-90d covariance port vol, 0.70, 1.00)

Everything is trailing; delivery features use bars <= t and the engine fills at
next open.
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


def _roll_mean_std(mat, window):
    """Trailing mean/std over `window` rows, NaN-aware, fully vectorised."""
    t_count, n_count = mat.shape
    valid = np.isfinite(mat)
    x = np.where(valid, mat, 0.0)
    cs = np.cumsum(x, axis=0)
    cs2 = np.cumsum(x * x, axis=0)
    cc = np.cumsum(valid.astype(np.float64), axis=0)
    mean = np.full_like(mat, np.nan)
    std = np.full_like(mat, np.nan)
    for t in range(window - 1, t_count):
        lo = t - window + 1
        s = cs[t] - (cs[lo - 1] if lo > 0 else 0.0)
        s2 = cs2[t] - (cs2[lo - 1] if lo > 0 else 0.0)
        c = cc[t] - (cc[lo - 1] if lo > 0 else 0.0)
        ok = c >= max(5, window // 2)
        with np.errstate(invalid="ignore", divide="ignore"):
            m = np.where(ok, s / np.maximum(c, 1.0), np.nan)
            var = np.where(ok, s2 / np.maximum(c, 1.0) - m * m, np.nan)
        mean[t] = m
        std[t] = np.sqrt(np.maximum(var, 0.0))
    return mean, std


def generate_signals(panel, params):
    pool = _i(params, "pool", 250, minimum=20)
    hold_n = _i(params, "hold_n", 20, minimum=5)
    vol_q = _f(params, "vol_quantile", 0.50)
    w_cap = _f(params, "weight_cap", 0.075)
    min_adv = _f(params, "min_adv_inr", 5.0e7)
    max_spread = _f(params, "max_spread_bps", 150.0)
    z_win = _i(params, "z_window", 60, minimum=20)
    w_money = _f(params, "w_money", 0.40)
    w_dp = _f(params, "w_dp", 0.15)
    w_flow = _f(params, "w_flow", 0.20)
    w_lv = _f(params, "w_lowvol", 0.30)
    w_mom = _f(params, "w_mom", 0.15)
    mom_leg = _i(params, "mom_leg", 120, minimum=40)
    ma_leg = _i(params, "ma_leg", 100, minimum=40)
    min_money_z = _f(params, "min_money_z", 0.0)
    min_dp_rel = _f(params, "min_dp_rel", -9.0)
    max_ov_z = _f(params, "max_ov_z", 2.5)
    adv_lo = _f(params, "adv_pct_lo", 0.0)
    spread_pct_hi = _f(params, "spread_pct_hi", 9.0)
    w_tight = _f(params, "w_tight", 0.0)
    min_history = _i(params, "min_history_bars", 130, minimum=60)
    adv_hi = _f(params, "adv_pct_hi", 1.0)
    calm_filter = int(params.get("calm_filter", 1))
    sticky = int(params.get("sticky", 1))
    target_vol = _f(params, "target_vol", 0.16)
    gross_min = _f(params, "gross_min", 0.70)
    cov_window = _i(params, "cov_window", 90, minimum=40)
    vol_floor = _f(params, "vol_floor", 0.006)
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
    adv = mats["adv_20d_inr"]
    vol20 = mats["vol_20d"]
    spread = mats["spread_proxy_bps"]
    deliv_qty = mats["deliv_qty"]
    deliv_per = mats["deliv_per"]
    volume = mats["volume"]
    t_count, n_count = close.shape

    with np.errstate(invalid="ignore", divide="ignore"):
        rets = np.full_like(close, np.nan)
        rets[1:] = close[1:] / close[:-1] - 1.0

    # Delivery block value in rupees, NaN where no delivery print.
    dm = deliv_qty * close
    dm = np.where(np.isfinite(dm) & (dm > 1.0) & np.isfinite(volume) & (volume > 0.0), dm, np.nan)
    log_dm = np.log(np.where(np.isfinite(dm), dm, np.nan))
    dm_mean, dm_std = _roll_mean_std(log_dm, z_win)
    with np.errstate(invalid="ignore", divide="ignore"):
        money_z = np.clip((log_dm - dm_mean) / (dm_std + 1e-4), -4.0, 4.0)

    # CLV-signed delivery balance: delivered blocks absorbed on up-closes
    # (accumulation) vs down-closes (distribution).
    rng = mats["adj_high"] - mats["adj_low"]
    with np.errstate(invalid="ignore", divide="ignore"):
        clv = np.where(rng > 1e-9, (close - mats["adj_low"]) / rng, 0.5)
    clv = np.clip(clv, 0.0, 1.0)
    signed = np.where(np.isfinite(dm), dm * (2.0 * clv - 1.0), np.nan)
    s_valid = np.isfinite(signed)
    s_x = np.where(s_valid, signed, 0.0)
    d_x = np.where(np.isfinite(dm), dm, 0.0)
    s_cs = np.cumsum(s_x, axis=0)
    d_cs = np.cumsum(d_x, axis=0)
    flow_win = _i(params, "flow_window", 20, minimum=5)
    flow_bal = np.full_like(close, np.nan)
    for t in range(flow_win, t_count):
        lo_f = t - flow_win
        s_sum = s_cs[t] - s_cs[lo_f - 1] if lo_f > 0 else s_cs[t]
        d_sum = d_cs[t] - d_cs[lo_f - 1] if lo_f > 0 else d_cs[t]
        with np.errstate(invalid="ignore", divide="ignore"):
            flow_bal[t] = np.where(d_sum > 1e9, np.clip(s_sum / (d_sum + 1.0), -1.0, 1.0), np.nan)

    # Delivery percentage normalisation (percent vs fraction invariant).
    med = np.nanmedian(deliv_per)
    dp = deliv_per / (100.0 if (np.isfinite(med) and med > 1.5) else 1.0)
    dp = np.clip(dp, 0.0, 1.0)
    dp = np.where(np.isfinite(volume) & (volume > 0.0) & np.isfinite(deliv_qty) & (deliv_qty > 0.0), dp, np.nan)
    dp_mean, _ = _roll_mean_std(dp, z_win)
    with np.errstate(invalid="ignore", divide="ignore"):
        dp_rel = np.clip(dp / (dp_mean + 1e-4) - 1.0, -1.0, 3.0)

    # 10-day overextension z (avoid chasing a spike).
    with np.errstate(invalid="ignore", divide="ignore"):
        ov = close / np.roll(close, 10, axis=0) - 1.0
    ov[:10, :] = np.nan
    ov_mean, ov_std = _roll_mean_std(ov, z_win)
    with np.errstate(invalid="ignore", divide="ignore"):
        ov_z = np.clip((ov - ov_mean) / (ov_std + 1e-4), -4.0, 4.0)

    def trailing_mean(window):
        out = np.full_like(close, np.nan)
        valid = np.isfinite(close)
        filled = np.where(valid, close, 0.0)
        cs = np.cumsum(filled, axis=0)
        cc = np.cumsum(valid.astype(np.float64), axis=0)
        for t in range(window - 1, t_count):
            lo = t - window + 1
            ps = cs[lo - 1] if lo > 0 else np.zeros(n_count)
            pc = cc[lo - 1] if lo > 0 else np.zeros(n_count)
            den = cc[t] - pc
            with np.errstate(invalid="ignore", divide="ignore"):
                out[t] = np.where(den >= window * 0.9, (cs[t] - ps) / np.maximum(den, 1.0), np.nan)
        return out

    sma = trailing_mean(ma_leg)
    mom = np.full_like(close, np.nan)
    for t in range(mom_leg, t_count):
        mom[t] = close[t] / close[t - mom_leg] - 1.0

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
    # Trailing count of real closes per name (seasoning filter).
    hist_count = np.cumsum(np.isfinite(close).astype(np.float64), axis=0)
    warmup = max(ma_leg, mom_leg, z_win) + 10
    comp = [idx for idx in comp if idx >= warmup]

    rows = []
    held = []
    for ridx in comp:
        ok = (
            tradable[ridx]
            & np.isfinite(adv[ridx])
            & (adv[ridx] >= min_adv)
            & np.isfinite(vol20[ridx])
            & (vol20[ridx] > 0.0)
            & np.isfinite(close[ridx])
            & (close[ridx] > 0.0)
            & np.isfinite(money_z[ridx])
        )
        sp = spread[ridx]
        ok &= ~np.isfinite(sp) | (sp <= max_spread)
        # Seasoned names only (enough real closes in the panel).
        if min_history > 0:
            ok &= hist_count[ridx] >= min_history
        cand = np.flatnonzero(ok)
        if cand.size < max(hold_n, 8):
            continue
        # Liquidity band: the delivery-flow edge lives in mid-liquidity names,
        # not in the very largest (where delivery prints are index noise).
        adv_pct_all = _rank01(adv[ridx][cand])
        band = (adv_pct_all >= adv_lo) & (adv_pct_all <= adv_hi)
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

        mz = money_z[ridx][calm]
        dpr = np.where(np.isfinite(dp_rel[ridx][calm]), dp_rel[ridx][calm], 0.0)
        ovz = np.where(np.isfinite(ov_z[ridx][calm]), ov_z[ridx][calm], 0.0)
        mom_v = np.where(np.isfinite(mom[ridx][calm]), mom[ridx][calm], -9.9)
        fb = np.where(np.isfinite(flow_bal[ridx][calm]), flow_bal[ridx][calm], 0.0)
        lv_v = _rank01(-vol20[ridx][calm])

        # Mild accumulation gate with a graceful fallback (keeps exposure high).
        gate = (mz >= min_money_z) & (ovz <= max_ov_z) & (dpr >= min_dp_rel)
        ungated = calm[gate]
        if ungated.size >= max(6, int(hold_n * 0.5)):
            calm = ungated
            mz = money_z[ridx][calm]
            dpr = np.where(np.isfinite(dp_rel[ridx][calm]), dp_rel[ridx][calm], 0.0)
            mom_v = np.where(np.isfinite(mom[ridx][calm]), mom[ridx][calm], -9.9)
            fb = np.where(np.isfinite(flow_bal[ridx][calm]), flow_bal[ridx][calm], 0.0)
            lv_v = _rank01(-vol20[ridx][calm])

        tight_v = _rank01(-np.where(np.isfinite(spread[ridx][calm]), spread[ridx][calm], 1e9))
        score = (
            w_money * _rank01(mz)
            + w_dp * _rank01(dpr)
            + w_flow * _rank01(fb)
            + w_lv * lv_v
            + w_mom * _rank01(mom_v)
            + w_tight * tight_v
        )
        ranked = calm[np.argsort(-score, kind="stable")]

        calm_set = set(int(p) for p in calm)
        target = [int(p) for p in held if int(p) in calm_set][:hold_n] if sticky else []
        for pos in ranked:
            if len(target) >= hold_n:
                break
            p = int(pos)
            if p not in target:
                target.append(p)
        held = target
        if len(target) < max(6, int(hold_n * 0.6)):
            continue

        sel = np.array(sorted(target), dtype=np.int64)
        inv = 1.0 / np.maximum(vol20[ridx][sel], vol_floor)
        w = inv / inv.sum()
        ma_row = sma[ridx][sel]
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
