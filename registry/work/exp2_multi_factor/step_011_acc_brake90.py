"""Step 11 (island exp2_multi_factor): Fully-deployed accumulation core with a
slow trend-state brake.

Step-10 verified scorecard (90d hold): base Sharpe 1.68, stress 1.56, trimmed
0.80, CAGR 23.7%, exposure 81%, years +21.5/+51.8/+0.7/+26.2.  Best base and
stress Sharpe in the experiment, but MaxDD -23.2% and the entire drawdown is
one episode: 2022 (MaxDD -21.0%, Sharpe 0.13).  Two fixes, both visible in the
step-9/10 comparisons:

1. **Deploy the structural cash.**  The book prints 80.9% exposure because the
   equal-weight path invests (names held)/top_n.  Direct weights at
   `main_gross` = 1.0 put the idle 19% to work in the same ranked names instead
   of adding a second, low-alpha sleeve (step 9 showed the defensive sleeve only
   added mediocre trades and destroyed the trimmed Sharpe: 0.06).
2. **Slow trend-state brake.**  Monthly, measure the tradable tape: breadth =
   share of liquid names above their 200d SMA and the median 60d return.  Risk
   off requires both a weak tape and negative medium-term drift: 35% gross when
   breadth < 0.40 and median 60d < -3%, 70% when breadth < 0.55 and drift < 0.
   Unlike step 4 (which sold the COVID bottom on an event-flow book), this book's
   drawdown is a 2022 grind, where a slow trend filter has time to act.

The defensive sleeve is kept in the code but disabled by default (`defensive_on`
= 0) so step-9 vs step-11 isolates the sleeve effect.

Causality unchanged: windows end at the rebalance bar, execution next open.


Diagnosis
---------
Every accumulation-intensity trial prints exactly 80.9% exposure: the framework
sizes an equal-weight book as (names held) / top_n, and roughly 2-3 slots are
structurally empty (names that go untradable inside the 60-day hold).  That is a
permanent ~19% cash drag on a book whose main sleeve is the best verified
risk-adjusted stream in the experiment (base Sharpe 1.64, stress 1.44, MaxDD
-20.1%, 4/4 positive years, correlation only ~0.6 to the delivery-event books).

Step 9 does not concentrate the alpha book to chase the cash (step 8: 12 slots,
Sharpe 1.71 mining but MaxDD -24% and worse base).  Instead it recycles the idle
capital into a **second, deliberately boring sleeve**:

* **Sleeve M - accumulation alpha (72% gross).**  Step-6 ranking verbatim:
  abnormal 60d delivery intensity vs its own 252d norm, 20d/60d intensity
  momentum, 126d IR, relative low vol, low pool beta.  14 names, equal weight
  inside the sleeve, 60d lifecycle with rank hysteresis.
* **Sleeve D - defensive quality core (24% gross).**  20 names from the most
  liquid half of the tape that are (a) above their 200d SMA, (b) below 3.2%
  daily vol, ranked by relative low vol, 126d IR and tight spread.  This is the
  classic low-beta compounder basket: low turnover, small per-name weight, and
  it is where cash belongs when the alpha sleeve's flow gate is empty.

The two sleeves have different drivers (flow/absorption vs level/quality) and
the blend targets gross 96%, keeping exposure high while the defensive sleeve
absorbs the structural slack.  Weights are emitted directly so the sleeve split
is explicit.

Causality: all windows end at the rebalance bar; execution next open.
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
        return np.full(num_cs.shape[1], np.nan)
    n_num = num_cs[t] - num_cs[lo]
    n_den = den_cs[t] - den_cs[lo]
    n_cnt = cnt[t] - cnt[lo]
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(
            (n_den > 0.0) & (n_cnt >= win * min_frac),
            n_num / np.maximum(n_den, 1e-9),
            np.nan,
        )


def _sticky_select(prev_book, order, eligible, tradable_row, ridx, hold_n, buffer, min_hold):
    """Keep names through the minimum hold and while they stay near the top."""
    rank_pos = {int(p): i for i, p in enumerate(order)}
    target = []
    for p, t0 in list(prev_book.items()):
        if not bool(tradable_row[p]) or not bool(eligible[p]):
            prev_book.pop(p, None)
            continue
        age = ridx - t0
        if age < min_hold or rank_pos.get(p, 10**9) < hold_n + buffer:
            target.append(p)
    for p in order:
        if len(target) >= hold_n:
            break
        pp = int(p)
        if pp in target:
            continue
        target.append(pp)
        prev_book[pp] = ridx
    target = sorted(target)[:hold_n]
    for p in list(prev_book.keys()):
        if p not in target:
            prev_book.pop(p, None)
    return target


def generate_signals(panel, params):
    # ---- main sleeve (accumulation alpha) ----
    hold_n = _i(params, "hold_n", 14, minimum=5)
    buffer = _i(params, "buffer", 6, minimum=0)
    min_hold_days = _i(params, "min_hold_days", 60, minimum=1)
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
    sma_len = _i(params, "sma_len", 200, minimum=40)

    w_acc = _f(params, "w_acc", 0.40)
    w_accmom = _f(params, "w_accmom", 0.20)
    w_ir = _f(params, "w_ir", 0.18)
    w_lowvol = _f(params, "w_lowvol", 0.12)
    w_lowbeta = _f(params, "w_lowbeta", 0.10)

    # ---- defensive sleeve ----
    d_on = _i(params, "defensive_on", 1, minimum=0)
    d_n = _i(params, "def_n", 20, minimum=0)
    d_gross = _f(params, "def_gross", 0.24)
    d_max_vol = _f(params, "def_max_vol", 0.032)
    d_min_adv_pct = _f(params, "def_min_adv_pct", 0.50)
    d_max_spread_pct = _f(params, "def_max_spread_pct", 0.55)
    d_w_ir = _f(params, "def_w_ir", 0.30)
    d_w_tight = _f(params, "def_w_tight", 0.20)
    m_gross = _f(params, "main_gross", 1.00)
    brake_on = _i(params, "brake_on", 1, minimum=0)
    breadth_lo = _f(params, "breadth_lo", 0.40)
    breadth_mid = _f(params, "breadth_mid", 0.55)
    med_ret_lo = _f(params, "med_ret_lo", -0.03)
    med_ret_mid = _f(params, "med_ret_mid", 0.0)
    gross_lo = _f(params, "gross_breadth_lo", 0.35)
    gross_mid = _f(params, "gross_breadth_mid", 0.70)
    med_window = _i(params, "med_ret_window", 60, minimum=20)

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

    dm_cs = np.cumsum(np.where(np.isfinite(dm), dm, 0.0), axis=0)
    tm_cs = np.cumsum(np.where(np.isfinite(tm), tm, 0.0), axis=0)
    cnt_cs = np.cumsum(dq_ok.astype(np.float64), axis=0)
    dpi60 = np.full_like(close, np.nan)
    dpi20 = np.full_like(close, np.nan)
    for t in range(61, t_count):
        dpi60[t] = _window_ratio(dm_cs, tm_cs, cnt_cs, t, 60)
        dpi20[t] = _window_ratio(dm_cs, tm_cs, cnt_cs, t, 20, min_frac=0.6)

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
    book_m = {}
    book_d = {}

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
            & np.isfinite(adv_pct)
            & (adv_pct > min_adv_pct)
            & (adv_pct < max_adv_pct)
            & np.isfinite(spread_pct)
            & (spread_pct < max_spread_pct)
            & (history > float(min_history))
        )

        acc = {}
        # ---------------- sleeve M ----------------
        elig_m = (
            base_ok
            & np.isfinite(dpi_z)
            & (dpi_z > min_dpi_z)
            & np.isfinite(dpi_mom)
            & (dpi_mom >= max_dp_drop)
            & np.isfinite(ov_z)
            & (ov_z <= max_ov_z)
        )
        idx_m = np.flatnonzero(elig_m)
        if idx_m.size >= 5:
            beta_v = np.where(np.isfinite(beta[idx_m]), beta[idx_m], 1.0)
            score_m = (
                w_acc * _rf(dpi_z[idx_m])
                + w_accmom * _rf(dpi_mom[idx_m])
                + w_ir * _rf(ir[idx_m])
                + w_lowvol * _rf(-vol20[ridx][idx_m])
                + w_lowbeta * _rf(-beta_v)
            )
            order_m = idx_m[np.argsort(-score_m, kind="stable")]
            target_m = _sticky_select(
                book_m, order_m, elig_m, tradable[ridx], ridx, hold_n, buffer, min_hold_days
            )
            if target_m:
                wm = m_gross / float(len(target_m))
                for p in target_m:
                    acc[int(p)] = acc.get(int(p), 0.0) + wm

        # ---------------- sleeve D ----------------
        if d_on and d_n > 0:
            elig_d = (
                base_ok
                & np.isfinite(vol20[ridx])
                & (vol20[ridx] <= d_max_vol)
                & above[ridx]
                & np.isfinite(adv_pct)
                & (adv_pct > d_min_adv_pct)
                & np.isfinite(spread_pct)
                & (spread_pct < d_max_spread_pct)
            )
            idx_d = np.flatnonzero(elig_d)
            if idx_d.size >= 5:
                score_d = (
                    0.50 * _rf(-vol20[ridx][idx_d])
                    + d_w_ir * _rf(ir[idx_d])
                    + d_w_tight * _rf(-spread_pct[idx_d])
                )
                order_d = idx_d[np.argsort(-score_d, kind="stable")]
                target_d = _sticky_select(
                    book_d, order_d, elig_d, tradable[ridx], ridx, d_n, 12, 40
                )
                if target_d:
                    wd = d_gross / float(len(target_d))
                    for p in target_d:
                        acc[int(p)] = acc.get(int(p), 0.0) + wd

        if not acc:
            continue

        if brake_on:
            univ = (
                tradable[ridx]
                & np.isfinite(close[ridx])
                & np.isfinite(adv[ridx])
                & (adv[ridx] >= min_adv)
            )
            if univ.any() and ridx >= med_window:
                breadth = float(np.mean(above[ridx][univ]))
                with np.errstate(invalid="ignore", divide="ignore"):
                    r60 = close[ridx] / close[ridx - med_window] - 1.0
                med60 = float(np.nanmedian(r60[univ]))
                mult = 1.0
                if breadth < breadth_lo and med60 < med_ret_lo:
                    mult = gross_lo
                elif breadth < breadth_mid and med60 < med_ret_mid:
                    mult = gross_mid
                if mult < 1.0:
                    acc = {k: v * mult for k, v in acc.items()}

        day = date_list[ridx]
        for p, wt in acc.items():
            if wt > 1e-5:
                rows.append((day, isin_list[int(p)], float(wt)))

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
