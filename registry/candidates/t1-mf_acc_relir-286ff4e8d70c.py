"""Step 19 (island exp2_multi_factor): Accumulation with a RELATIVE IR gate.

Step 18 showed that an *absolute* IR126 >= 0 eligibility gate makes 2022 worse
(-5.4% vs +0.2%), not better: the book empties only after the drawdown has
already happened and then re-enters late.  Any absolute level filter on a
monthly book is a lagging sell rule.

Step 19 keeps the same idea but makes it **cross-sectional**, which is
regime-free: a name must rank above the *median* IR of the currently eligible
pool (`min_ir_mode = "median"`, default).  The book therefore always fills,
but it rotates into the names with the strongest own risk-adjusted drift
relative to their peers - in 2022 that is the PSU/defensive/value leadership
rather than the de-rating growth complex.  `min_ir_mode = "abs"` reproduces
step 18 and `"off"` reproduces step 13, so the three variants are directly
comparable.

Everything else (soft 200d trend confirmation, 5% trend bonus, 14 slots, 90d
hold, 1% deadband) is unchanged from step 13.

Original design note follows.

Step 13 (soft trend, 90d hold, 14 slots) verifies at base Sharpe 1.67, stress
1.55, trimmed 0.74, years +18.1/+55.6/+0.2/+31.5 and MaxDD -22.0% - with the
whole drawdown again in 2022.  The 200d-SMA filter alone does not stop it: in a
slow de-rating a name can sit marginally above a falling SMA while its
risk-adjusted drift is already negative.

Step 18 adds the cleanest possible quality check on top: eligibility also
requires a **non-negative 126d information ratio** (`min_ir`, default 0.0;
skip the last 5 bars).  A name is only bought when its own return-per-unit-risk
is non-negative, which mechanically empties the book in the middle of a bear
market instead of absorbing delivery into a falling price.

Because the gate is absolute, exposure will fall in 2022 - the intent - while the
min-exposure gate only asks for 55% time-weighted and 55% active days.  All other
step-13 settings carry over (soft trend confirmation, 5% trend bonus, 14 slots,
90d hold, 1% deadband).

Original design note follows.

Step-10/12 evidence: the accumulation core with 90d holds and 14 slots is the
best verified stream in the experiment (base Sharpe 1.68, stress 1.56, trimmed
0.80, years +21.5/+51.8/+0.7/+26.2, exposure 81%).  Its entire drawdown is 2022
(MaxDD -21.0%, Sharpe 0.12): a slow de-rating where a name can keep absorbing
delivery while the price keeps falling - the classic value trap.  Delivery
accumulation measures *who is buying*, not whether the trend is working.

Step 13 adds the missing confirmation as an eligibility mode:

* `require_trend = 0` - off (step-6 behaviour);
* `require_trend = 1` - hard: a name must trade above its own 200d SMA;
* `require_trend = 2` - soft (default): above the 200d SMA **or** exhibiting
  exceptional absorption (`dpi_z >= trend_exempt_z`, default 1.5), so a genuine
  block accumulation below the trend is not thrown away, but ordinary
  falling-knife flow is.

The trend state is causal (close vs trailing 200d SMA including today).  A small
`w_trend` rank bonus (default 0.05) further prefers names whose absorption is
already being confirmed by price.  Everything else is step 6.

Original design note follows.

Step-5 verified scorecard: base Sharpe 1.63, stress 1.35, trimmed 0.79, MaxDD
-17.7%, exposure 78%, years +20.9/+35.2/+5.7/+34.9, 8/9 gates (only the
experiment-level PBO).  The one visible inefficiency is that the book is only
78% invested because `--weighting equal` divides by `top_n` and the eligibility
filters sometimes leave fewer than 14 names.  Step 6 loosens the *gate* (not the
ranking) so all 14 slots fill: min accumulation z -0.3 instead of 0, intensity
momentum floor -0.5, 10d overextension ceiling 3.0, 200d history.  The ranking,
the 60d hold and the risk tilt are unchanged, so this isolates the effect of
deploying the last ~20% of capital into the marginal ranked names.

Original design note follows.

Different mechanism, not a re-parametrisation of the event books
-----------------------------------------------------------------
Steps 3-4 (and every delivery island trial) rank *event* flow: a 60d z-score of
one day's delivery money, i.e. "did a block print today?".  That book is 0.88
correlated with `deliv_softflow_m12` - same alpha, slightly worse.

This candidate asks a different question: **which names are being absorbed
slowly and persistently?**  Define delivery intensity as the value-weighted
delivery share over a window,

    dpi_w(t) = sum_{w} delivered_money / sum_{w} traded_money

(delivered_money = delivered_qty x close, traded_money = volume x close).  A
name whose 60d delivery intensity sits far above its own 252d norm is being
accumulated into demat accounts month after month - institutional absorption,
not a one-day block.  The ratio is also self-normalising: it needs no price
trend, no vol level, and no absolute turnover threshold.

Ranking (all cross-sectional, same-day):
  * 0.40  abnormal accumulation  - z of dpi_60 versus its own trailing 252d;
  * 0.20  accumulation momentum  - dpi_20 / dpi_60 - 1 (intensity rising);
  * 0.18  quality trend          - 126d information ratio (skipped 5 bars);
  * 0.12  calm                  - relative low vol_20d;
  * 0.10  low market beta        - beta vs the equal-weight tradable pool over
                                  252d, so crash-sensitive flow names are
                                  down-ranked before the crash, not after.

Eligibility is deliberately loose (dpi_z > 0, delivery intensity not
collapsing, 10d overextension z <= 2.5) so the book is always full: 14 names,
equal weight, monthly, framework 60d minimum hold, 1% deadband.  No cash gate.

Causality: every window ends at the rebalance bar; execution is next open.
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
    return np.where(np.isfinite(r), r, 0.0)


def _xrank(values):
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
    return np.where(ok, mean, np.nan), std


def _window_ratio(num_cs, den_cs, cnt, t, win, min_frac=0.7):
    lo = t - win
    if lo < 0:
        n = np.full(num_cs.shape[1], np.nan)
        return n
    n_num = num_cs[t] - num_cs[lo]
    n_den = den_cs[t] - den_cs[lo]
    n_cnt = cnt[t] - cnt[lo]
    with np.errstate(invalid="ignore", divide="ignore"):
        out = np.where((n_den > 0.0) & (n_cnt >= win * min_frac), n_num / np.maximum(n_den, 1e-9), np.nan)
    return out


def generate_signals(panel, params):
    min_adv = _f(params, "min_adv_inr", 2.0e7)
    min_adv_pct = _f(params, "min_adv_pct", 0.30)
    max_adv_pct = _f(params, "max_adv_pct", 0.97)
    max_spread_pct = _f(params, "max_spread_pct", 0.70)
    min_history = _i(params, "min_history", 200, minimum=40)

    z_win = _i(params, "z_win", 60, minimum=20)
    z_long = _i(params, "z_long", 252, minimum=60)
    min_dpi_z = _f(params, "min_dpi_z", -0.30)
    max_dp_drop = _f(params, "max_dp_rel", -0.50)
    max_ov_z = _f(params, "max_ov_z", 3.0)

    ir_window = _i(params, "ir_window", 126, minimum=40)
    ir_skip = _i(params, "ir_skip", 5, minimum=0)
    beta_window = _i(params, "beta_window", 252, minimum=60)

    w_acc = _f(params, "w_acc", 0.40)
    w_accmom = _f(params, "w_accmom", 0.20)
    w_ir = _f(params, "w_ir", 0.18)
    w_lowvol = _f(params, "w_lowvol", 0.12)
    w_lowbeta = _f(params, "w_lowbeta", 0.10)
    w_trend = _f(params, "w_trend", 0.05)
    sma_len = _i(params, "sma_len", 200, minimum=40)
    require_trend = _i(params, "require_trend", 2, minimum=0)
    min_ir = _f(params, "min_ir", 0.0)
    min_ir_mode = str(params.get("min_ir_mode", "median"))
    trend_exempt_z = _f(params, "trend_exempt_z", 1.5)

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
            "tradable_mask",
            "limit_lock_mask",
            "adv_20d_inr",
            "vol_20d",
            "volume",
            "deliv_qty",
            "spread_proxy_bps",
        ],
    )
    close = mats["adj_close"]
    tradable = np.nan_to_num(mats["tradable_mask"], nan=0.0) > 0.5
    unlocked = np.nan_to_num(mats["limit_lock_mask"], nan=0.0) <= 0.5
    adv = mats["adv_20d_inr"]
    vol20 = mats["vol_20d"]
    volume = mats["volume"]
    dq = mats["deliv_qty"]
    spread = mats["spread_proxy_bps"]
    t_count, n_count = close.shape

    dq_ok = (
        np.isfinite(dq)
        & (np.nan_to_num(dq, nan=0.0) > 0.0)
        & (np.nan_to_num(volume, nan=0.0) > 0.0)
        & np.isfinite(close)
    )
    with np.errstate(invalid="ignore", divide="ignore"):
        dm = np.where(dq_ok, np.nan_to_num(dq, nan=0.0) * close, np.nan)
        tm = np.where(dq_ok, np.nan_to_num(volume, nan=0.0) * close, np.nan)
        rets_d = np.full_like(close, np.nan)
        rets_d[1:] = close[1:] / close[:-1] - 1.0
        ov = np.full_like(close, np.nan)
        ov[10:] = close[10:] / close[:-10] - 1.0
        os_ratio = np.where(dq_ok, np.nan_to_num(dq, nan=0.0) / np.maximum(np.nan_to_num(volume, nan=0.0), 1.0), np.nan)

    dm_cs = np.cumsum(np.where(np.isfinite(dm), dm, 0.0), axis=0)
    tm_cs = np.cumsum(np.where(np.isfinite(tm), tm, 0.0), axis=0)
    cnt_cs = np.cumsum(dq_ok.astype(np.float64), axis=0)

    # daily-value-weighted delivery intensity at two horizons, all dates
    dpi60 = np.full_like(close, np.nan)
    dpi20 = np.full_like(close, np.nan)
    for t in range(61, t_count):
        dpi60[t] = _window_ratio(dm_cs, tm_cs, cnt_cs, t, 60)
        dpi20[t] = _window_ratio(dm_cs, tm_cs, cnt_cs, t, 20, min_frac=0.6)

    # 200d SMA / trend state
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
    warmup = max(z_long + 5, ir_window + ir_skip + 5, beta_window + 5, sma_len, min_history) + 1
    comp = [idx for idx in comp if idx >= warmup]

    rows = []
    for ridx in comp:
        adv_pct = _xrank(adv[ridx])
        spread_pct = _xrank(spread[ridx])

        dz_mean, dz_std = _roll_stats(dpi60, ridx, z_long, int(z_long * 0.75))
        with np.errstate(invalid="ignore", divide="ignore"):
            dpi_z = np.clip((dpi60[ridx] - dz_mean) / (dz_std + 1e-6), -4.0, 4.0)
        with np.errstate(invalid="ignore", divide="ignore"):
            dpi_mom = np.clip(dpi20[ridx] / (dpi60[ridx] + 1e-6) - 1.0, -1.0, 2.0)

        ov_mean, ov_std = _roll_stats(ov, ridx, z_win, z_win // 2)
        with np.errstate(invalid="ignore", divide="ignore"):
            ov_z = np.clip((ov[ridx] - ov_mean) / (ov_std + 1e-4), -4.0, 4.0)

        hi = ridx - ir_skip
        block = rets_d[max(0, hi + 1 - ir_window) : hi + 1, :]
        mu, sd = _block_stats(block)
        with np.errstate(invalid="ignore", divide="ignore"):
            ir = np.where(sd > 1e-6, mu / sd, np.nan)

        # beta vs equal-weight pool
        b_lo = max(0, ridx + 1 - beta_window)
        b_blk = rets_d[b_lo : ridx + 1, :]
        with np.errstate(invalid="ignore"):
            pool_r = np.nanmean(np.where(np.isfinite(b_blk), b_blk, np.nan), axis=1)
        pool_dev = pool_r - np.nanmean(pool_r)
        var_pool = np.nanmean(pool_dev * pool_dev)
        if np.isfinite(var_pool) and var_pool > 1e-12:
            dev = np.where(np.isfinite(b_blk), b_blk - np.nanmean(b_blk, axis=0), 0.0)
            beta = (dev * pool_dev[:, None]).sum(axis=0) / max(b_blk.shape[0] - 1, 1) / var_pool
        else:
            beta = np.ones(n_count)

        dp_rel = dpi_mom  # intensity momentum doubles as the "not collapsing" check
        history = np.isfinite(close[: ridx + 1, :]).sum(axis=0)

        base_ok = (
            tradable[ridx]
            & unlocked[ridx]
            & np.isfinite(adv[ridx])
            & (adv[ridx] >= min_adv)
            & np.isfinite(close[ridx])
            & (close[ridx] > 0.0)
            & np.isfinite(vol20[ridx])
            & (vol20[ridx] > 0.0)
            & np.isfinite(dpi_z)
            & (dpi_z > min_dpi_z)
            & np.isfinite(dp_rel)
            & (dp_rel >= max_dp_drop)
            & np.isfinite(ov_z)
            & (ov_z <= max_ov_z)
            & np.isfinite(adv_pct)
            & (adv_pct > min_adv_pct)
            & (adv_pct < max_adv_pct)
            & np.isfinite(spread_pct)
            & (spread_pct < max_spread_pct)
            & (history > float(min_history))
        )
        elig = base_ok.copy()
        if min_ir_mode == "abs":
            elig = elig & np.isfinite(ir) & (ir >= min_ir)
        elif min_ir_mode == "median":
            pool_idx = np.flatnonzero(base_ok & np.isfinite(ir))
            if pool_idx.size >= 20:
                med_ir = float(np.nanmedian(ir[pool_idx]))
                elig = elig & np.isfinite(ir) & (ir >= med_ir)
        if require_trend == 1:
            elig = elig & above[ridx]
        elif require_trend == 2:
            elig = elig & (above[ridx] | (np.isfinite(dpi_z) & (dpi_z >= trend_exempt_z)))
        idx_sel = np.flatnonzero(elig)
        if idx_sel.size < 14:
            continue

        beta_v = np.where(np.isfinite(beta[idx_sel]), beta[idx_sel], 1.0)
        score = (
            w_acc * _rf(dpi_z[idx_sel])
            + w_accmom * _rf(dpi_mom[idx_sel])
            + w_ir * _rf(ir[idx_sel])
            + w_lowvol * _rf(-vol20[ridx][idx_sel])
            + w_lowbeta * _rf(-beta_v)
            + w_trend * _rf(above[ridx][idx_sel].astype(np.float64))
        )
        day = date_list[ridx]
        for p, s in zip(idx_sel, score):
            rows.append((day, isin_list[int(p)], float(s)))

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
