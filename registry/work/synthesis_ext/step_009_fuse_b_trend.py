"""Synthesis step 9: direct-weight fusion of Sleeve A (`ramp20`) and Sleeve B
(`deliv_m_c10`) at a fixed capital split.

Fix relative to step 2 (attribution probe `fuse_bonly_probe`)
-------------------------------------------------------------
Running the step-2 candidate with ``share_a=0`` produced only Sharpe 0.86 /
CAGR 10.0% / DD -23.2%, nowhere near the parent `deliv_m_c10` (1.63 / 28.2%).
The cause was lifecycle, not signal: the parent relies on the *framework's*
``min_holding_days=60``, which freezes a name into the book for 60 trading days
even after it stops screening (delivery surges are one-day events, so almost no
name re-qualifies the next month).  Step 2 re-screened every month and
liquidated anything that did not print a new surge, so it clipped the multi-week
accumulation drift that is the whole edge.  Step 5 replicates the framework
semantics explicitly: a name entering the flow book is forced for
``hold_b_days`` regardless of today's screen, exits early only if untradable,
and competes on score again once its freeze expires (equal-weight renormalised
over the resulting 10-name book).

Why a capital split rather than one ranking
-------------------------------------------
Step 1 (adaptive breadth) showed that `ramp20`'s low exposure is not a sizing
bug: when it relaxes the "full 20-name slate" requirement it is invested ~78%
of the time, CAGR rises 10.2% -> 17.2%, but Sharpe falls 1.88 -> 1.54 and
max drawdown doubles to -19.6%.  The sleeve's cash months are a *quality/defence
filter*: the low-vol slate is empty exactly when the tape is turbulent.

So the right use of the cash months is not to force Sleeve A to trade, it is to
hold a **second, orthogonal sleeve** that earns its keep at a different point of
the cycle.  The two flagship sleeves are 0.38 correlated, so a blend is
risk arithmetic rather than curve fitting:

    vol_AB = sqrt(wA^2*sa^2 + wB^2*sb^2 + 2*r*wA*wB*sa*sb)
           = sqrt(.36*5.2^2 + .16*16.0^2 + 2*.38*.6*.4*5.2*16.0) ~= 8.1%
    ret_AB = .6*10.2 + .4*28.2 = 17.4%
    SR_AB  ~= 2.1

which is strictly better than either parent on a risk-adjusted basis and, more
importantly, keeps a defensive core on while the flow sleeve carries the return.

Implementation
--------------
* Sleeve A is the parent verbatim (252d IR rank, 160-name ADV pool, vol <= 1.2%,
  budget-relative covariance vol target, full-slate requirement).  Its weights
  are multiplied by ``share_a`` so 60% of capital is its hard ceiling; the rest
  of that 60% simply stays in cash, exactly as in the parent.
* Sleeve B reproduces the delivery-money surge screen causally in numpy:
  log delivery-money z (60d), delivery-share expansion, stretch veto on the
  10d return, ADV-percentile band, spread-percentile gate, and a churn exit
  (volume spike with a collapsing delivery share).  It is sticky for
  ``hold_b_days`` and vol-targeted at ``target_vol_b`` inside its 40% slice.
* Both sleeves are emitted on the same monthly calendar as weighted target
  weights (``--weighting direct``), so the single output vector is the true
  portfolio.  A name chosen by both sleeves has its weights summed and capped.

Causality: every window ends at the signal bar ``ridx``; execution is next open.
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


def _xrank(values):
    """Polars ``_xrank`` semantics: average_rank / count over finite values only.

    Ranks are taken over the *whole* same-day cross-section and only then used by
    the eligibility filters, exactly like ``expr.rank("average").over("trade_date")
    / expr.count().over("trade_date")`` in the parent candidate.
    """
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


def _roll_stats(matrix, t, win, min_samples):
    hi = t + 1
    lo = max(0, hi - win)
    block = matrix[lo:hi, :]
    cnt = np.isfinite(block).sum(axis=0).astype(np.float64)
    with np.errstate(invalid="ignore"):
        safe = np.where(np.isfinite(block), block, 0.0)
        total = safe.sum(axis=0)
        mean = np.where(cnt > 0, total / np.maximum(cnt, 1.0), np.nan)
        dev = np.where(np.isfinite(block), block - mean[None, :], 0.0)
        var = (dev * dev).sum(axis=0) / np.maximum(cnt - 1.0, 1.0)
        std = np.sqrt(np.maximum(var, 0.0))
    ok = cnt >= float(min_samples)
    mean = np.where(ok, mean, np.nan)
    std = np.where(ok, std, np.nan)
    return mean, std


def _clip(arr, lo, hi):
    return np.clip(arr, lo, hi)


def generate_signals(panel, params):
    # ---- sleeve A: low-vol / trailing-IR core (parent `ramp20`) ----
    window = _i(params, "window", 120, minimum=40)
    pool = _i(params, "pool", 160, minimum=10)
    hold_n = _i(params, "hold_n", 20, minimum=5)
    w_cap = _f(params, "weight_cap", 0.06)
    min_adv = _f(params, "min_adv_inr", 2.0e7)
    vol_lo = _f(params, "vol_lo", 0.004)
    vol_hi = _f(params, "vol_hi", 0.012)
    target_vol_a = _f(params, "target_vol", 0.12)
    gross_min = _f(params, "gross_min", 0.30)
    vol_floor = _f(params, "vol_floor", 0.012)
    ir_window = _i(params, "ir_window", 252, minimum=40)
    ir_skip = _i(params, "ir_skip", 5, minimum=0)
    ir_min = _i(params, "ir_min_window", 80, minimum=40)
    stop_loss = _f(params, "stop_loss", 0.20)

    # ---- sleeve B: delivery-money surge (parent `deliv_m_c10`) ----
    z_win = _i(params, "z_win", 60, minimum=20)
    min_history = _i(params, "min_history", 200, minimum=40)
    min_adv_pct = _f(params, "min_adv_pct", 0.45)
    max_adv_pct = _f(params, "max_adv_pct", 1.0)
    max_spread_pct = _f(params, "max_spread_pct", 0.40)
    min_money_z = _f(params, "min_money_z", 0.70)
    min_dp_rel = _f(params, "min_dp_rel", 0.0)
    max_ov_z = _f(params, "max_ov_z", 2.0)
    w_money = _f(params, "w_money", 0.50)
    w_dpshare = _f(params, "w_dpshare", 0.30)
    w_tight = _f(params, "w_tight", 0.20)
    n_b = _i(params, "n_b", 10, minimum=3)
    b_trend_sma = _i(params, "b_trend_sma", 0, minimum=0)
    hold_b = _i(params, "hold_b_days", 60, minimum=5)
    target_vol_b = _f(params, "target_vol_b", 0.16)
    gross_min_b = _f(params, "gross_min_b", 0.45)

    # ---- capital split ----
    share_a = _f(params, "share_a", 0.60)
    share_b = _f(params, "share_b", 0.40)
    hard_cap = _f(params, "hard_cap", 0.09)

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
            "adv_20d_inr",
            "vol_20d",
            "volume",
            "deliv_qty",
            "deliv_per",
            "spread_proxy_bps",
        ],
    )
    close = mats["adj_close"]
    tradable = np.nan_to_num(mats["tradable_mask"], nan=0.0) > 0.5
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
    dp = _clip(mats["deliv_per"] / dp_scale, 0.0, 1.0)
    valid_dp = np.isfinite(mats["deliv_per"]) & (np.nan_to_num(volume, nan=0.0) > 0.0) & (
        np.nan_to_num(dq, nan=0.0) > 0.0
    )
    dp = np.where(valid_dp, dp, np.nan)

    dq_ok = np.isfinite(dq) & (np.nan_to_num(dq, nan=0.0) > 0.0) & np.isfinite(close)
    dv = np.where(dq_ok, np.maximum(np.nan_to_num(dq, nan=0.0) * close, 1.0), np.nan)
    with np.errstate(invalid="ignore", divide="ignore"):
        log_dv = np.log(dv)
        rets_d = np.full_like(close, np.nan)
        rets_d[1:] = close[1:] / close[:-1] - 1.0
        ov = np.full_like(close, np.nan)
        ov[10:] = close[10:] / close[:-10] - 1.0
    log_vol = np.log(np.nan_to_num(volume, nan=0.0) + 1.0)

    bars = np.cumsum(np.isfinite(close).astype(np.float64), axis=0)

    sma_b = None
    if b_trend_sma > 0:
        _valid = np.isfinite(close)
        _filled = np.where(_valid, close, 0.0)
        _csum = np.cumsum(_filled, axis=0)
        _ccnt = np.cumsum(_valid.astype(np.float64), axis=0)
        sma_b = np.full_like(close, np.nan)
        for t in range(b_trend_sma - 1, t_count):
            lo = t - b_trend_sma + 1
            ps = _csum[lo - 1] if lo > 0 else np.zeros(n_count)
            pc = _ccnt[lo - 1] if lo > 0 else np.zeros(n_count)
            num = _csum[t] - ps
            den = _ccnt[t] - pc
            with np.errstate(invalid="ignore", divide="ignore"):
                sma_b[t] = np.where(
                    den >= b_trend_sma * 0.9, num / np.maximum(den, 1.0), np.nan
                )

    comp = []
    last_key = None
    for idx, day in enumerate(date_list):
        key = (day.year, day.month)
        if key != last_key:
            comp.append(idx)
            last_key = key
    warmup = max(window, ir_min + ir_skip, min_history, z_win) + 2
    comp = [idx for idx in comp if idx >= warmup]

    rows = []
    entry_a, px_a = {}, {}
    entry_b = {}

    for ridx in comp:
        acc = {}

        # ---------------- Sleeve A ----------------
        ok = (
            tradable[ridx]
            & np.isfinite(adv[ridx])
            & (adv[ridx] >= min_adv)
            & np.isfinite(vol20[ridx])
            & (vol20[ridx] >= vol_lo)
            & (vol20[ridx] <= vol_hi)
            & np.isfinite(close[ridx])
            & (close[ridx] > 0.0)
        )
        cand = np.flatnonzero(ok)
        if cand.size >= hold_n:
            order = np.argsort(-adv[ridx][cand], kind="stable")
            cand = cand[order[:pool]]
            cand_set = set(int(c) for c in cand)

            hi = ridx - ir_skip
            lo = max(0, hi - ir_window + 1)
            block = rets_d[lo : hi + 1, :]
            mu = np.nanmean(block, axis=0)
            sd = np.nanstd(block, axis=0)
            with np.errstate(invalid="ignore", divide="ignore"):
                ir_row = np.where(sd > 1e-6, mu / sd, np.nan)
            ir_v = np.where(np.isfinite(ir_row[cand]), ir_row[cand], -9.9)
            ranked = cand[np.argsort(-_rank01(ir_v), kind="stable")]

            kept = []
            for pos in list(entry_a.keys()):
                px = close[ridx, pos]
                if pos not in cand_set or not bool(tradable[ridx, pos]) or not np.isfinite(px):
                    entry_a.pop(pos, None)
                    px_a.pop(pos, None)
                    continue
                gain = px / px_a[pos] - 1.0
                if gain <= -stop_loss:
                    entry_a.pop(pos, None)
                    px_a.pop(pos, None)
                else:
                    kept.append(pos)

            target = list(kept)
            for pos in ranked:
                if len(target) >= hold_n:
                    break
                p = int(pos)
                if p in entry_a:
                    continue
                target.append(p)
                entry_a[p] = ridx
                px_a[p] = float(close[ridx, p])

            if len(target) >= hold_n:
                sel = np.array(sorted(target), dtype=np.int64)
                inv = 1.0 / np.maximum(vol20[ridx][sel], vol_floor)
                w = inv / inv.sum()
                w = np.minimum(w, w_cap)
                w = w / w.sum()
                lo = max(0, ridx - window + 1)
                blk = close[lo + 1 : ridx + 1, :][:, sel] / close[lo:ridx, :][:, sel] - 1.0
                blk = np.where(np.isfinite(blk), blk, 0.0)
                if blk.shape[0] >= 30 and blk.shape[1] >= 2:
                    cov = np.atleast_2d(np.cov(blk, rowvar=False, ddof=1))
                    pvol = float(np.sqrt(max(float(w @ cov @ w), 1e-12) * _ANN))
                    gross = float(np.clip(target_vol_a / max(pvol, 1e-6), gross_min, 1.0))
                else:
                    gross = 1.0
                gross *= 0.98 * share_a
                for p, wi in zip(sel, w):
                    acc[int(p)] = acc.get(int(p), 0.0) + float(wi * gross)

        # ---------------- Sleeve B ----------------
        mz_mean, mz_std = _roll_stats(log_dv, ridx, z_win, z_win // 2)
        with np.errstate(invalid="ignore", divide="ignore"):
            money_z = _clip((log_dv[ridx] - mz_mean) / (mz_std + 1e-4), -4.0, 4.0)
        dp_mean, _ = _roll_stats(dp, ridx, z_win, z_win // 2)
        with np.errstate(invalid="ignore", divide="ignore"):
            dp_rel = _clip(dp[ridx] / (dp_mean + 1e-4) - 1.0, -1.0, 3.0)
        ov_mean, ov_std = _roll_stats(ov, ridx, z_win, z_win // 2)
        with np.errstate(invalid="ignore", divide="ignore"):
            ov_z = _clip((ov[ridx] - ov_mean) / (ov_std + 1e-4), -4.0, 4.0)
        lv_mean, lv_std = _roll_stats(log_vol, ridx, 60, 30)
        with np.errstate(invalid="ignore", divide="ignore"):
            vol_z = _clip((log_vol[ridx] - lv_mean) / (lv_std + 1e-6), -4.0, 4.0)

        adv_pct = _xrank(adv[ridx])
        spread_pct = _xrank(spread[ridx])

        churn = (vol_z > 1.5) & (dp_rel < -0.15)
        elig = (
            tradable[ridx]
            & (bars[ridx] > float(min_history))
            & np.isfinite(money_z)
            & (money_z >= min_money_z)
            & np.isfinite(dp_rel)
            & (dp_rel >= min_dp_rel)
            & np.isfinite(ov_z)
            & (ov_z <= max_ov_z)
            & ~np.nan_to_num(churn, nan=False).astype(bool)
            & np.isfinite(adv_pct)
            & (adv_pct > min_adv_pct)
            & (adv_pct < max_adv_pct)
            & np.isfinite(spread_pct)
            & (spread_pct < max_spread_pct)
        )

        # Framework stickiness replication: a name entering the flow book is
        # *forced* for hold_b_days regardless of the current screen, exactly as
        # `min_holding_days` does in the parent's equal-weighted run.
        forced_b = []
        for pos in list(entry_b.keys()):
            if not bool(tradable[ridx, pos]):
                entry_b.pop(pos, None)
                continue
            if ridx - entry_b[pos] < hold_b:
                forced_b.append(pos)
            else:
                dropped = entry_b.pop(pos, None)
                if dropped is not None:
                    pass

        if sma_b is not None:
            trend_ok = np.isfinite(sma_b[ridx]) & (close[ridx] > sma_b[ridx])
            elig = elig & trend_ok

        score_full = (
            w_money * _xrank(money_z)
            + w_dpshare * _xrank(dp_rel)
            + w_tight * _xrank(-spread_pct)
        )
        b_idx = np.flatnonzero(elig & np.isfinite(score_full))
        slots = max(n_b - len(forced_b), 0)
        chosen_b = list(forced_b)
        if b_idx.size and slots > 0:
            score_b = score_full[b_idx]
            order = np.argsort(-score_b, kind="stable")
            for j in order:
                if len(chosen_b) >= n_b:
                    break
                p = int(b_idx[j])
                if p in entry_b:
                    continue
                chosen_b.append(p)
                entry_b[p] = ridx

        if chosen_b:
            sel_b = np.array(sorted(chosen_b), dtype=np.int64)
            wb = np.ones(sel_b.size, dtype=np.float64) / float(sel_b.size)
            lo = max(0, ridx - window + 1)
            blk = close[lo + 1 : ridx + 1, :][:, sel_b] / close[lo:ridx, :][:, sel_b] - 1.0
            blk = np.where(np.isfinite(blk), blk, 0.0)
            if blk.shape[0] >= 30 and blk.shape[1] >= 2:
                cov = np.atleast_2d(np.cov(blk, rowvar=False, ddof=1))
                pvol = float(np.sqrt(max(float(wb @ cov @ wb), 1e-12) * _ANN))
                gross_b = float(
                    np.clip(target_vol_b / max(pvol, 1e-6), gross_min_b, 1.0)
                )
            else:
                gross_b = 1.0
            gross_b *= share_b
            for p, wi in zip(sel_b, wb):
                acc[int(p)] = acc.get(int(p), 0.0) + float(wi * gross_b)

        if not acc:
            continue

        day = date_list[ridx]
        for p, wval in acc.items():
            weight = min(float(wval), hard_cap)
            if weight > 1e-5:
                rows.append((day, isin_list[p], weight))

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
