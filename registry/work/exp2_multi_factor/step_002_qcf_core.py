"""Step 2 (island exp2_multi_factor): Quality-Confirmed Flow Core (QCF).

Why this shape
--------------
Step 1's plain 4-pillar rank (relative vol + IR + delivery + spread, inverse-vol,
always-on) printed only Sharpe 0.62 / CAGR 10% / DD -41%: mixing five rank
pillars at once diluted the one signal that actually carries information in
this dataset - **institutional delivery flow** - and the monthly "crash
throttle" only fired *after* the fall, i.e. it sold the bottom.

Step 2 keeps the multi-factor idea but makes it hierarchical instead of a flat
blend:

1. **Flow is the gate.**  A name must be accumulating (60d delivery-money
   z >= 0.3, delivery-share not collapsing) and must not be stretched
   (10d overextension z <= 3).  This is the proven NSE block-accumulation edge.
2. **Quality ranks the survivors.**  Among names with institutional demand,
   prefer (a) signed delivery flow balance (delivery money executed on
   up-closes vs down-closes, 20d), (b) 126d information ratio, (c) calm
   relative vol, (d) trend persistence above the 200d SMA, and (e) tight
   spread (cost efficiency).  Delivery *direction* is what separates
   accumulation from distribution - the step-1 book ignored the sign.
3. **Equal-ish risk.**  Direct weights, inverse-vol capped at 9%, covariance
   vol target 15% with an **85% gross floor** so the book is nearly always
   invested (the min-exposure gate forbids cash-hiding).
4. **Slow systemic brake (gross only).**  When the median liquid name is
   below its 200d SMA (breadth < 0.38) the book runs 35% gross, and 70% at
   breadth < 0.55.  This is a *trend-state* filter evaluated monthly, not a
   drawdown timer: it is the only mechanism that can keep the March-2020
   drawdown inside -20% while staying invested through every normal quarter.

Causality: all windows end at the rebalance bar, execution next open.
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
    out = np.full(values.size, np.nan)
    idx = np.flatnonzero(np.isfinite(values))
    if idx.size == 0:
        return out
    vals = values[idx]
    order = np.argsort(vals, kind="stable")
    ranks = np.empty(idx.size, dtype=np.float64)
    ranks[order] = np.arange(idx.size, dtype=np.float64) / max(idx.size - 1, 1)
    out[idx] = ranks
    return out


def _rf(values):
    r = _rank01(values)
    return np.where(np.isfinite(r), r, -1.0)


def _xrank(values):
    """average-rank / count over finite values (polars _xrank semantics)."""
    out = np.full(values.size, np.nan)
    idx = np.flatnonzero(np.isfinite(values))
    if idx.size == 0:
        return out
    vals = values[idx]
    order = np.argsort(vals, kind="stable")
    ordered = vals[order]
    ranks = np.empty(idx.size, dtype=np.float64)
    i = 0
    n = idx.size
    while i < n:
        j = i
        while j + 1 < n and ordered[j + 1] == ordered[i]:
            j += 1
        ranks[i : j + 1] = 0.5 * ((i + 1) + (j + 1))
        i = j + 1
    unsorted = np.empty(n, dtype=np.float64)
    unsorted[order] = ranks
    out[idx] = unsorted / float(n)
    return out


def _block_stats(block, min_frac=0.6):
    cnt = np.isfinite(block).sum(axis=0).astype(np.float64)
    with np.errstate(invalid="ignore"):
        safe = np.where(np.isfinite(block), block, 0.0)
        mean = safe.sum(axis=0) / np.maximum(cnt, 1.0)
        dev = np.where(np.isfinite(block), block - mean[None, :], 0.0)
        var = (dev * dev).sum(axis=0) / np.maximum(cnt - 1.0, 1.0)
        std = np.sqrt(np.maximum(var, 0.0))
    ok = cnt >= max(block.shape[0] * min_frac, 10.0)
    return np.where(ok, mean, np.nan), np.where(ok, std, np.nan)


def _roll_stats(matrix, t, win, min_samples):
    block = matrix[max(0, t + 1 - win) : t + 1, :]
    cnt = np.isfinite(block).sum(axis=0).astype(np.float64)
    with np.errstate(invalid="ignore"):
        safe = np.where(np.isfinite(block), block, 0.0)
        mean = safe.sum(axis=0) / np.maximum(cnt, 1.0)
        dev = np.where(np.isfinite(block), block - mean[None, :], 0.0)
        var = (dev * dev).sum(axis=0) / np.maximum(cnt - 1.0, 1.0)
        std = np.sqrt(np.maximum(var, 0.0))
    ok = cnt >= float(min_samples)
    return np.where(ok, mean, np.nan), np.where(ok, std, np.nan)


def generate_signals(panel, params):
    # ---- universe ----
    pool = _i(params, "pool", 260, minimum=20)
    hold_n = _i(params, "hold_n", 14, minimum=5)
    min_adv = _f(params, "min_adv_inr", 2.0e7)
    min_adv_pct = _f(params, "min_adv_pct", 0.30)
    max_adv_pct = _f(params, "max_adv_pct", 0.99)
    max_spread_pct = _f(params, "max_spread_pct", 0.75)

    # ---- flow gate ----
    z_win = _i(params, "z_win", 60, minimum=20)
    min_history = _i(params, "min_history", 200, minimum=40)
    min_money_z = _f(params, "min_money_z", 0.30)
    min_dp_rel = _f(params, "min_dp_rel", -0.20)
    max_ov_z = _f(params, "max_ov_z", 3.0)
    flow_win = _i(params, "flow_win", 20, minimum=5)

    # ---- quality ranks ----
    ir_window = _i(params, "ir_window", 126, minimum=40)
    ir_skip = _i(params, "ir_skip", 5, minimum=0)
    sma_len = _i(params, "sma_len", 200, minimum=40)
    w_money = _f(params, "w_money", 0.28)
    w_dp = _f(params, "w_dp", 0.14)
    w_flow = _f(params, "w_flow", 0.20)
    w_ir = _f(params, "w_ir", 0.18)
    w_lowvol = _f(params, "w_lowvol", 0.12)
    w_trend = _f(params, "w_trend", 0.08)
    w_tight = _f(params, "w_tight", 0.00)

    # ---- sizing ----
    weight_cap = _f(params, "weight_cap", 0.09)
    target_vol = _f(params, "target_vol", 0.15)
    gross_min = _f(params, "gross_min", 0.85)
    cov_window = _i(params, "cov_window", 126, minimum=40)
    breadth_lo = _f(params, "breadth_lo", 0.38)
    breadth_mid = _f(params, "breadth_mid", 0.55)
    gross_lo = _f(params, "gross_breadth_lo", 0.35)
    gross_mid = _f(params, "gross_breadth_mid", 0.70)
    brake_on = _i(params, "brake_on", 1, minimum=0)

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
            "volume",
            "deliv_qty",
            "deliv_per",
            "spread_proxy_bps",
        ],
    )
    close = mats["adj_close"]
    high = mats["adj_high"]
    low = mats["adj_low"]
    tradable = np.nan_to_num(mats["tradable_mask"], nan=0.0) > 0.5
    unlocked = np.nan_to_num(mats["limit_lock_mask"], nan=0.0) <= 0.5
    adv = mats["adv_20d_inr"]
    vol20 = mats["vol_20d"]
    volume = mats["volume"]
    dq = mats["deliv_qty"]
    spread = mats["spread_proxy_bps"]
    t_count, n_count = close.shape

    dp_scale = 1.0
    med_dp = np.nanmedian(mats["deliv_per"])
    if np.isfinite(med_dp) and med_dp > 1.5:
        dp_scale = 100.0
    dp = np.clip(mats["deliv_per"] / dp_scale, 0.0, 1.0)
    valid_dp = (
        np.isfinite(mats["deliv_per"])
        & (np.nan_to_num(volume, nan=0.0) > 0.0)
        & (np.nan_to_num(dq, nan=0.0) > 0.0)
    )
    dp = np.where(valid_dp, dp, np.nan)

    dq_ok = np.isfinite(dq) & (np.nan_to_num(dq, nan=0.0) > 0.0) & np.isfinite(close)
    with np.errstate(invalid="ignore", divide="ignore"):
        dm = np.where(dq_ok, np.maximum(np.nan_to_num(dq, nan=0.0) * close, 1.0), np.nan)
        log_dm = np.log(dm)
        rets_d = np.full_like(close, np.nan)
        rets_d[1:] = close[1:] / close[:-1] - 1.0
        ov = np.full_like(close, np.nan)
        ov[10:] = close[10:] / close[:-10] - 1.0

    # close-location value: was the delivery done on an up-close or a down-close?
    rng = high - low
    with np.errstate(invalid="ignore", divide="ignore"):
        clv = np.where(rng > 1e-9, (close - low) / np.maximum(rng, 1e-9), 0.5)
    clv = np.clip(np.nan_to_num(clv, nan=0.5), 0.0, 1.0)
    signed_dm = np.where(dq_ok, np.nan_to_num(dm, nan=0.0) * (2.0 * clv - 1.0), np.nan)

    # 200d SMA per name and market breadth
    valid_close = np.isfinite(close)
    filled = np.where(valid_close, close, 0.0)
    csum = np.cumsum(filled, axis=0)
    ccnt = np.cumsum(valid_close.astype(np.float64), axis=0)
    sma = np.full_like(close, np.nan)
    for t in range(sma_len - 1, t_count):
        prev_s = csum[t - sma_len] if t >= sma_len else np.zeros(n_count)
        prev_c = ccnt[t - sma_len] if t >= sma_len else np.zeros(n_count)
        num = csum[t] - prev_s
        den = ccnt[t] - prev_c
        with np.errstate(invalid="ignore", divide="ignore"):
            sma[t] = np.where(den >= sma_len * 0.6, num / np.maximum(den, 1.0), np.nan)
    above = np.isfinite(sma) & np.isfinite(close) & (close > sma)

    comp = []
    last_key = None
    for idx, day in enumerate(date_list):
        key = (day.year, day.month)
        if key != last_key:
            comp.append(idx)
            last_key = key
    warmup = max(z_win + 5, ir_window + ir_skip + 5, sma_len, min_history) + 1
    comp = [idx for idx in comp if idx >= warmup]

    rows = []
    held = set()

    for ridx in comp:
        ok = (
            tradable[ridx]
            & unlocked[ridx]
            & np.isfinite(adv[ridx])
            & (adv[ridx] >= min_adv)
            & np.isfinite(vol20[ridx])
            & (vol20[ridx] > 0.0)
            & np.isfinite(close[ridx])
            & (close[ridx] > 0.0)
        )
        cand = np.flatnonzero(ok)
        if cand.size < hold_n + 3:
            continue
        order = np.argsort(-adv[ridx][cand], kind="stable")
        cand = cand[order[:pool]]

        adv_pct = _xrank(adv[ridx])
        spread_pct = _xrank(spread[ridx])

        mz_mean, mz_std = _roll_stats(log_dm, ridx, z_win, z_win // 2)
        with np.errstate(invalid="ignore", divide="ignore"):
            money_z = np.clip((log_dm[ridx] - mz_mean) / (mz_std + 1e-4), -4.0, 4.0)
        dp_mean, _ = _roll_stats(dp, ridx, z_win, z_win // 2)
        with np.errstate(invalid="ignore", divide="ignore"):
            dp_rel = np.clip(dp[ridx] / (dp_mean + 1e-4) - 1.0, -1.0, 3.0)
        ov_mean, ov_std = _roll_stats(ov, ridx, z_win, z_win // 2)
        with np.errstate(invalid="ignore", divide="ignore"):
            ov_z = np.clip((ov[ridx] - ov_mean) / (ov_std + 1e-4), -4.0, 4.0)

        s_sum = np.nansum(np.where(np.isfinite(signed_dm[max(0, ridx + 1 - flow_win) : ridx + 1, :]), signed_dm[max(0, ridx + 1 - flow_win) : ridx + 1, :], np.nan), axis=0)
        d_sum = np.nansum(np.where(np.isfinite(dm[max(0, ridx + 1 - flow_win) : ridx + 1, :]), dm[max(0, ridx + 1 - flow_win) : ridx + 1, :], np.nan), axis=0)
        with np.errstate(invalid="ignore", divide="ignore"):
            flow_bal = np.clip(s_sum / (d_sum + 1.0), -1.0, 1.0)
        flow_bal = np.where(np.isfinite(flow_bal), flow_bal, 0.0)

        hi = ridx - ir_skip
        block = rets_d[max(0, hi + 1 - ir_window) : hi + 1, :]
        mu, sd = _block_stats(block)
        with np.errstate(invalid="ignore", divide="ignore"):
            ir = np.where(sd > 1e-6, mu / sd, np.nan)

        history = np.isfinite(close[: ridx + 1, :]).sum(axis=0)

        elig_full = (
            np.isfinite(money_z)
            & (money_z >= min_money_z)
            & np.isfinite(dp_rel)
            & (dp_rel >= min_dp_rel)
            & np.isfinite(ov_z)
            & (ov_z <= max_ov_z)
            & np.isfinite(adv_pct)
            & (adv_pct > min_adv_pct)
            & (adv_pct < max_adv_pct)
            & np.isfinite(spread_pct)
            & (spread_pct < max_spread_pct)
            & (history > float(min_history))
        )
        idx_sel = cand[elig_full[cand]]
        if idx_sel.size < hold_n:
            continue

        score = (
            w_money * _rf(money_z[idx_sel])
            + w_dp * _rf(dp_rel[idx_sel])
            + w_flow * _rf(flow_bal[idx_sel])
            + w_ir * _rf(ir[idx_sel])
            + w_lowvol * _rf(-vol20[ridx][idx_sel])
            + w_trend * _rf(above[ridx][idx_sel].astype(np.float64))
            + w_tight * _rf(-spread_pct[idx_sel])
        )
        order_s = np.argsort(-score, kind="stable")
        picked = idx_sel[order_s[:hold_n]]
        # hysteresis: names already held that are still eligible stay in
        keep = np.array([p for p in held if p in set(int(x) for x in idx_sel)], dtype=np.int64)
        if keep.size:
            rest = np.array([p for p in picked if p not in set(int(x) for x in keep)], dtype=np.int64)
            picked = np.concatenate([keep, rest])[:hold_n]
        held = set(int(x) for x in picked)
        sel = np.sort(picked.astype(np.int64))

        vol_sel = np.where(np.isfinite(vol20[ridx][sel]), vol20[ridx][sel], 0.02)
        inv = 1.0 / np.maximum(vol_sel, 0.004)
        w = inv / inv.sum()
        w = np.minimum(w, weight_cap)
        w = w / w.sum()

        lo = max(0, ridx - cov_window + 1)
        blk = close[lo + 1 : ridx + 1, :][:, sel] / close[lo:ridx, :][:, sel] - 1.0
        blk = np.where(np.isfinite(blk), blk, 0.0)
        if blk.shape[0] >= 40 and blk.shape[1] >= 2:
            cov = np.atleast_2d(np.cov(blk, rowvar=False, ddof=1))
            pvol = float(np.sqrt(max(float(w @ cov @ w), 1e-12) * _ANN))
            gross = float(np.clip(target_vol / max(pvol, 1e-6), gross_min, 1.0))
        else:
            gross = gross_min

        if brake_on:
            breadth = float(np.mean(above[ridx][cand]))
            if breadth < breadth_lo:
                gross *= gross_lo
            elif breadth < breadth_mid:
                gross *= gross_mid

        day = date_list[ridx]
        for p, wi in zip(sel, w):
            weight = min(float(wi * gross), weight_cap)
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
