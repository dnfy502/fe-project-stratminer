"""Step 1 (island exp2_multi_factor): Unified 4-Pillar Institutional Rank.

Charter
-------
Build a *single* monthly book of 16 names that is nearly always invested
(no absolute ``vol_hi`` cash gate) and that earns its return from the
cross-section, not from a handful of lucky trades.  Four orthogonal pillars
are combined as same-day cross-sectional ranks inside a 250-name liquid pool:

1. **relative low-vol / downside-vol** - rank of ``vol_20d`` (lower is better).
   Relative rank, so it adapts to the tape (March 2020 does not empty the
   book the way an absolute 1.2% vol ceiling does).
2. **risk-adjusted trend** - 126d and 252d information ratio (mean/std of
   daily returns, skipped 5 bars), averaged after ranking.  This is the
   ``ramp20`` edge expressed without its absolute vol band.
3. **institutional delivery flow** - 60d z-score of log delivery *money*
   (delivered qty x close) plus delivery-share expansion versus its own
   60d mean.  A name is rewarded for being accumulated into demat accounts,
   which is a slow, price-independent signal.
4. **liquidity efficiency** - tight ``spread_proxy_bps`` percentile, i.e. the
   names that are cheap to trade, which is where a 16-name monthly book can
   actually realise its paper alpha.

Risk control is *relative and always-on*:
* inverse-vol weights capped at 10% per name, so no single flow event can
  dominate the book (this is what protects the top-5% trimmed Sharpe);
* a covariance vol target with a **75% gross floor**, so the book cannot hide
  in cash for months;
* a hard crash throttle that only cuts gross (to 40%) when the pool is both
  below its 200d SMA in breadth *and* down >12% over 20 days - a rare
  systemic-breakout brake, not a directional timer;
* selection hysteresis (enter top 16, keep until rank 24) plus a 1% rebalance
  deadband to keep turnover and cost drag low.

Causality: every window ends at the signal bar; execution is next open.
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


def _col(frame, names):
    for name in names:
        if name in frame.columns:
            return name
    raise KeyError(f"none of {names} present in panel")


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
    """Percentile rank in [0, 1]; NaN -> -inf so they sort last."""
    n = values.size
    if n == 0:
        return values
    out = np.full(n, np.nan)
    idx = np.flatnonzero(np.isfinite(values))
    if idx.size == 0:
        return out
    vals = values[idx]
    order = np.argsort(vals, kind="stable")
    ranks = np.empty(idx.size, dtype=np.float64)
    ranks[order] = np.arange(idx.size, dtype=np.float64) / max(idx.size - 1, 1)
    out[idx] = ranks
    return out


def _rank_fill(values):
    r = _rank01(values)
    return np.where(np.isfinite(r), r, -1.0)


def _block_mean_std(block, min_samples=None):
    cnt = np.isfinite(block).sum(axis=0).astype(np.float64)
    with np.errstate(invalid="ignore"):
        safe = np.where(np.isfinite(block), block, 0.0)
        mean = safe.sum(axis=0) / np.maximum(cnt, 1.0)
        dev = np.where(np.isfinite(block), block - mean[None, :], 0.0)
        var = (dev * dev).sum(axis=0) / np.maximum(cnt - 1.0, 1.0)
        std = np.sqrt(np.maximum(var, 0.0))
    need = block.shape[0] * 0.6 if min_samples is None else float(min_samples)
    ok = cnt >= need
    return np.where(ok, mean, np.nan), np.where(ok, std, np.nan)


def _roll_mean_std(matrix, t, win, min_samples):
    hi = t + 1
    lo = max(0, hi - win)
    block = matrix[lo:hi, :]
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
    dp_col = _col(panel, ("delivered_pct", "deliv_per"))
    dq_col = _col(panel, ("delivered_qty", "deliv_qty"))
    spread_col = _col(panel, ("cs_spread_bps", "spread_proxy_bps"))
    adv_col = _col(panel, ("adv_20d_lacs", "adv_20d_inr"))
    tradable_col = _col(panel, ("tradable", "tradable_mask"))

    # ---- universe / book shape ----
    pool = _i(params, "pool", 250, minimum=20)
    hold_n = _i(params, "hold_n", 16, minimum=6)
    buffer = _i(params, "buffer", 8, minimum=0)
    min_adv = _f(params, "min_adv_inr", 2.0e7)
    vol_floor_abs = _f(params, "vol_floor_abs", 0.003)
    vol_cap_abs = _f(params, "vol_cap_abs", 0.045)

    # ---- pillars ----
    ir_fast = _i(params, "ir_window", 126, minimum=40)
    ir_slow = _i(params, "ir_window_slow", 252, minimum=60)
    ir_skip = _i(params, "ir_skip", 5, minimum=0)
    ir_min_samples = _i(params, "ir_min_samples", 100, minimum=40)
    z_win = _i(params, "z_win", 60, minimum=20)
    mom_look = _i(params, "mom_lookback", 126, minimum=20)
    mom_skip = _i(params, "mom_skip", 21, minimum=0)

    w_vol = _f(params, "w_vol", 0.25)
    w_ir = _f(params, "w_ir", 0.30)
    w_deliv = _f(params, "w_deliv", 0.25)
    w_tight = _f(params, "w_tight", 0.10)
    w_mom = _f(params, "w_mom", 0.10)
    w_beta = _f(params, "w_beta", 0.0)
    w_dp = _f(params, "w_deliv_dp", 0.40)

    # ---- sizing / risk ----
    weight_cap = _f(params, "weight_cap", 0.10)
    target_vol = _f(params, "target_vol", 0.14)
    gross_min = _f(params, "gross_min", 0.75)
    gross_max = _f(params, "gross_max", 1.0)
    cov_window = _i(params, "cov_window", 126, minimum=40)
    crash_scale = _f(params, "crash_scale", 0.40)
    mid_scale = _f(params, "mid_scale", 0.80)
    breadth_lo = _f(params, "breadth_lo", 0.18)
    breadth_hi = _f(params, "breadth_hi", 0.34)
    crash_ret20 = _f(params, "crash_ret20", -0.12)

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
            tradable_col,
            adv_col,
            "vol_20d",
            "volume",
            dq_col,
            dp_col,
            spread_col,
        ],
    )
    close = mats["adj_close"]
    tradable = np.nan_to_num(mats[tradable_col], nan=0.0) > 0.5
    adv = mats[adv_col]
    vol20 = mats["vol_20d"]
    volume = mats["volume"]
    dq = mats[dq_col]
    spread = mats[spread_col]
    t_count, n_count = close.shape

    # delivery share, normalised to a fraction
    dp_scale = 1.0
    med_dp = np.nanmedian(mats[dp_col])
    if np.isfinite(med_dp) and med_dp > 1.5:
        dp_scale = 100.0
    dp = np.clip(mats[dp_col] / dp_scale, 0.0, 1.0)
    valid_dp = (
        np.isfinite(mats[dp_col])
        & (np.nan_to_num(volume, nan=0.0) > 0.0)
        & (np.nan_to_num(dq, nan=0.0) > 0.0)
    )
    dp = np.where(valid_dp, dp, np.nan)

    dq_ok = np.isfinite(dq) & (np.nan_to_num(dq, nan=0.0) > 0.0) & np.isfinite(close)
    with np.errstate(invalid="ignore", divide="ignore"):
        dv = np.where(dq_ok, np.maximum(np.nan_to_num(dq, nan=0.0) * close, 1.0), np.nan)
        log_dv = np.log(dv)
        rets_d = np.full_like(close, np.nan)
        rets_d[1:] = close[1:] / close[:-1] - 1.0
        mom = np.full_like(close, np.nan)
        mom[mom_look:] = (
            close[mom_look - mom_skip : t_count - mom_skip]
            / close[: t_count - mom_look]
            - 1.0
        )

    # monthly rebalance dates (first trading day of each month)
    comp = []
    last_key = None
    for idx, day in enumerate(date_list):
        key = (day.year, day.month)
        if key != last_key:
            comp.append(idx)
            last_key = key
    warmup = max(ir_fast + ir_skip + 5, z_win + 5, mom_look + mom_skip + 5, 60)
    comp = [idx for idx in comp if idx >= warmup]

    # equal-weight pool proxy for the crash throttle
    with np.errstate(invalid="ignore"):
        cs_ret = np.nanmean(np.where(np.isfinite(rets_d), rets_d, np.nan), axis=1)
    cs_ret = np.nan_to_num(cs_ret, nan=0.0)
    proxy = np.cumprod(1.0 + cs_ret)
    proxy_sma = np.full(t_count, np.nan)
    for t in range(199, t_count):
        proxy_sma[t] = proxy[t - 199 : t + 1].mean()
    with np.errstate(invalid="ignore", divide="ignore"):
        proxy_ret20 = np.where(
            np.arange(t_count) >= 21, proxy / np.roll(proxy, 21) - 1.0, np.nan
        )

    # 200d breadth of the tradable tape (causal, close vs trailing SMA)
    valid_close = np.isfinite(close)
    filled = np.where(valid_close, close, 0.0)
    csum = np.cumsum(filled, axis=0)
    ccnt = np.cumsum(valid_close.astype(np.float64), axis=0)
    sma200 = np.full_like(close, np.nan)
    for t in range(199, t_count):
        prev_s = csum[t - 200] if t >= 200 else np.zeros(n_count)
        prev_c = ccnt[t - 200] if t >= 200 else np.zeros(n_count)
        num = csum[t] - prev_s
        den = ccnt[t] - prev_c
        with np.errstate(invalid="ignore", divide="ignore"):
            sma200[t] = np.where(den >= 120.0, num / np.maximum(den, 1.0), np.nan)
    above = np.isfinite(sma200) & np.isfinite(close) & (close > sma200)

    rows = []
    entry_rank = {}  # isin index -> rank at entry (for hysteresis bookkeeping)

    for ridx in comp:
        ok = (
            tradable[ridx]
            & np.isfinite(adv[ridx])
            & (adv[ridx] >= min_adv)
            & np.isfinite(vol20[ridx])
            & (vol20[ridx] >= vol_floor_abs)
            & (vol20[ridx] <= vol_cap_abs)
            & np.isfinite(close[ridx])
            & (close[ridx] > 0.0)
        )
        cand = np.flatnonzero(ok)
        if cand.size < hold_n + 4:
            entry_rank = {}
            continue
        order = np.argsort(-adv[ridx][cand], kind="stable")
        cand = cand[order[:pool]]

        # ---- pillar 1: relative vol (short window + medium window) ----
        vol_v = vol20[ridx][cand]
        v_fast = np.where(np.isfinite(vol_v), vol_v, np.nanmax(vol_v) if np.isfinite(vol_v).any() else 1.0)

        hi = ridx - ir_skip
        lo_fast = max(0, hi - ir_fast + 1)
        block_fast = rets_d[lo_fast : hi + 1, :]
        mu_f, sd_f = _block_mean_std(block_fast)
        lo_slow = max(0, hi - ir_slow + 1)
        block_slow = rets_d[lo_slow : hi + 1, :]
        mu_s, sd_s = _block_mean_std(block_slow, min_samples=ir_min_samples)
        with np.errstate(invalid="ignore", divide="ignore"):
            ir_f = np.where(sd_f > 1e-6, mu_f / sd_f, np.nan)
            ir_s = np.where(sd_s > 1e-6, mu_s / sd_s, np.nan)

        # beta vs the equal-weight pool over the fast window (crash sensitivity)
        pool_r = np.nanmean(np.where(np.isfinite(block_fast), block_fast, np.nan), axis=1)
        pool_dev = pool_r - np.nanmean(pool_r)
        var_pool = np.nanmean(pool_dev * pool_dev)
        if np.isfinite(var_pool) and var_pool > 1e-12:
            dev = np.where(np.isfinite(block_fast), block_fast - np.nanmean(block_fast, axis=0), 0.0)
            cov = (dev * pool_dev[:, None]).sum(axis=0) / max(block_fast.shape[0] - 1, 1)
            beta = cov / var_pool
        else:
            beta = np.full(n_count, np.nan)

        # ---- pillar 2 ----
        ir_f_v = ir_f[cand]
        ir_s_v = ir_s[cand]
        beta_v = beta[cand]
        mom_v = mom[ridx][cand]

        # ---- pillar 3: delivery flow ----
        mz_mean, mz_std = _roll_mean_std(log_dv, ridx, z_win, z_win // 2)
        with np.errstate(invalid="ignore", divide="ignore"):
            money_z = np.clip((log_dv[ridx] - mz_mean) / (mz_std + 1e-4), -4.0, 4.0)
        dp_mean, _ = _roll_mean_std(dp, ridx, z_win, z_win // 2)
        with np.errstate(invalid="ignore", divide="ignore"):
            dp_rel = np.clip(dp[ridx] / (dp_mean + 1e-4) - 1.0, -1.0, 3.0)

        # ---- pillar 4: tight spread ----
        spr_v = spread[ridx][cand]

        score = (
            w_vol * _rank_fill(-v_fast)
            + w_ir * (0.5 * _rank_fill(ir_f_v) + 0.5 * _rank_fill(ir_s_v))
            + w_deliv
            * (
                (1.0 - w_dp) * _rank_fill(money_z[cand])
                + w_dp * _rank_fill(dp_rel[cand])
            )
            + w_tight * _rank_fill(-spr_v)
            + w_mom * _rank_fill(mom_v)
            - w_beta * _rank_fill(beta_v)
        )

        # ---- sticky selection with hysteresis ----
        order = np.argsort(-score, kind="stable")
        rank_of = np.empty(cand.size, dtype=np.int64)
        rank_of[order] = np.arange(cand.size)
        held = []
        for pos in entry_rank:
            loc = np.flatnonzero(cand == pos)
            if loc.size == 0:
                continue
            if rank_of[loc[0]] <= hold_n + buffer and bool(tradable[ridx, pos]):
                held.append(int(pos))
        target = list(held)
        for loc in order:
            if len(target) >= hold_n:
                break
            p = int(cand[loc])
            if p not in target:
                target.append(p)
        if not target:
            entry_rank = {}
            continue
        entry_rank = {p: 0 for p in target}

        # ---- inverse-vol weights, capped ----
        sel = np.array(sorted(target), dtype=np.int64)
        vol_sel = np.where(
            np.isfinite(vol20[ridx][sel]), vol20[ridx][sel], np.nanmedian(vol20[ridx][sel])
        )
        inv = 1.0 / np.maximum(vol_sel, vol_floor_abs)
        w = inv / inv.sum()
        w = np.minimum(w, weight_cap)
        w = w / w.sum()

        # ---- covariance vol target with a hard gross floor ----
        lo = max(0, ridx - cov_window + 1)
        blk = close[lo + 1 : ridx + 1, :][:, sel] / close[lo:ridx, :][:, sel] - 1.0
        blk = np.where(np.isfinite(blk), blk, 0.0)
        if blk.shape[0] >= 40 and blk.shape[1] >= 2:
            cov = np.atleast_2d(np.cov(blk, rowvar=False, ddof=1))
            pvol = float(np.sqrt(max(float(w @ cov @ w), 1e-12) * _ANN))
            gross = float(np.clip(target_vol / max(pvol, 1e-6), gross_min, gross_max))
        else:
            gross = gross_min

        # ---- systemic crash throttle (rare, gross-only) ----
        breadth = float(np.mean(above[ridx][cand]))
        r20 = proxy_ret20[ridx]
        if breadth < breadth_lo and np.isfinite(r20) and r20 < crash_ret20:
            gross *= crash_scale
        elif breadth < breadth_hi and np.isfinite(r20) and r20 < crash_ret20:
            gross *= mid_scale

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
