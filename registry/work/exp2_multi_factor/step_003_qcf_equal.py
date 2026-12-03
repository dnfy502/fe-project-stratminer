"""Step 3 (island exp2_multi_factor): QCF-Equal - quality-confirmed flow ranking
emitted as a plain cross-sectional score, so the framework's `--weighting equal`
+ `min_holding_days` lifecycle owns the position management.

Diagnosis carried over from step 2
----------------------------------
Step 2 (same ranking, direct/inverse-vol weights, monthly re-decision) printed
Sharpe 1.09 / CAGR 18.4% / DD -27.3%.  The concurrent delivery island's
`deliv_softflow_m12` prints 1.75 / 40% / -35% with the *same* flow gate family
but a different lifecycle: equal weights, 12 names, `min_holding_days=60`.
Delivery accumulation is a slow (multi-week) mechanism: it needs the position
to be held through the post-event drift instead of being re-ranked away next
month.  Step 3 therefore keeps the ranking but hands lifecycle to the framework:

* equal-weight top-12, monthly rebalance, 60-day minimum hold, 1% deadband;
* no cash brake and no vol targeting, so gross stays ~100% every month (the
  min-exposure gate; also the honest way to measure the raw alpha);
* the ranking adds my island's multi-factor quality layer on top of the flow
  gate: CLV-signed 20d delivery balance (accumulation vs distribution),
  126d information ratio, relative low-vol, 200d trend persistence and
  spread efficiency.

Universe is the mid/large liquid band (ADV percentile 0.40-0.97) where delivery
information is least arbitraged and the cost per trade is survivable.

Causality: trailing windows end at the rebalance bar; execution is next open.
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
    return np.where(ok, mean, np.nan), np.where(ok, std, np.nan)


def generate_signals(panel, params):
    min_adv = _f(params, "min_adv_inr", 2.0e7)
    min_adv_pct = _f(params, "min_adv_pct", 0.40)
    max_adv_pct = _f(params, "max_adv_pct", 0.97)
    max_spread_pct = _f(params, "max_spread_pct", 0.65)

    z_win = _i(params, "z_win", 60, minimum=20)
    min_history = _i(params, "min_history", 240, minimum=40)
    min_money_z = _f(params, "min_money_z", 0.55)
    min_dp_rel = _f(params, "min_dp_rel", 0.0)
    max_ov_z = _f(params, "max_ov_z", 2.2)
    flow_win = _i(params, "flow_win", 20, minimum=5)

    ir_window = _i(params, "ir_window", 126, minimum=40)
    ir_skip = _i(params, "ir_skip", 5, minimum=0)
    sma_len = _i(params, "sma_len", 200, minimum=40)

    w_money = _f(params, "w_money", 0.30)
    w_dp = _f(params, "w_dp", 0.14)
    w_flow = _f(params, "w_flow", 0.20)
    w_ir = _f(params, "w_ir", 0.16)
    w_lowvol = _f(params, "w_lowvol", 0.12)
    w_trend = _f(params, "w_trend", 0.08)
    w_tight = _f(params, "w_tight", 0.00)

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

    rng = high - low
    with np.errstate(invalid="ignore", divide="ignore"):
        clv = np.where(rng > 1e-9, (close - low) / np.maximum(rng, 1e-9), 0.5)
    clv = np.clip(np.nan_to_num(clv, nan=0.5), 0.0, 1.0)
    signed_dm = np.where(dq_ok, np.nan_to_num(dm, nan=0.0) * (2.0 * clv - 1.0), np.nan)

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
    for ridx in comp:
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

        lo_f = max(0, ridx + 1 - flow_win)
        s_blk = signed_dm[lo_f : ridx + 1, :]
        d_blk = dm[lo_f : ridx + 1, :]
        s_sum = np.where(np.isfinite(s_blk), s_blk, 0.0).sum(axis=0)
        d_sum = np.where(np.isfinite(d_blk), d_blk, 0.0).sum(axis=0)
        with np.errstate(invalid="ignore", divide="ignore"):
            flow_bal = np.clip(s_sum / (d_sum + 1.0), -1.0, 1.0)

        hi = ridx - ir_skip
        block = rets_d[max(0, hi + 1 - ir_window) : hi + 1, :]
        mu, sd = _block_stats(block)
        with np.errstate(invalid="ignore", divide="ignore"):
            ir = np.where(sd > 1e-6, mu / sd, np.nan)

        history = np.isfinite(close[: ridx + 1, :]).sum(axis=0)

        elig = (
            tradable[ridx]
            & unlocked[ridx]
            & np.isfinite(adv[ridx])
            & (adv[ridx] >= min_adv)
            & np.isfinite(close[ridx])
            & (close[ridx] > 0.0)
            & np.isfinite(vol20[ridx])
            & (vol20[ridx] > 0.0)
            & np.isfinite(money_z)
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
        idx_sel = np.flatnonzero(elig)
        if idx_sel.size < 12:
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
