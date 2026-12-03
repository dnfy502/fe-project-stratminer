"""Step 2 (island exp2_rel_lowvol): relative low-vol + trend tilt, broad book.

Step 1 diagnosis (t1-rlv_ir_core_v1-38e773991526)
-------------------------------------------------
The relative low-vol book was fully invested (85% exposure, 98% active days) and
delivered +32% in 2021 / +30% in 2023, but (a) IR-252 ranking bought 2019's
winners right before the COVID crash (2020 Sharpe 0.05, MaxDD -35.8%), (b) 2022
was -4.8%, and (c) the top-5% trade trim collapsed the edge to 0.22 because the
P&L sat in a handful of big IR winners.

Structural changes (kept inside the charter: no absolute vol cutoff, always
invested)
---------------------------------------------------------------------------
1. **Soft trend tilt instead of a hard trend gate.**  Names below their 100d SMA
   stay in the book but at 60% of their risk weight, so a February-2020 style
   breakdown trims the book's effective beta without ever going to cash.
2. **Low-vol + momentum blend** (not pure IR) inside the calm subset.  This
   avoids paying up for 2019's most-extended winners.
3. **Breadth-adaptive ranking**: when the share of the liquid pool above its
   200d SMA drops below 0.35 the score flips toward the calmest names.
4. **Wider book (24 names, 6% cap)** so the top-5% trade trim cannot remove a
   dominant share of the P&L, and slower rotation (sticky holdings + deadband).

All features are trailing: vol/momentum/SMA use bars <= t, covariance uses
returns strictly up to the rebalance date.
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


def generate_signals(panel, params):
    pool = _i(params, "pool", 250, minimum=20)
    hold_n = _i(params, "hold_n", 24, minimum=5)
    vol_q = _f(params, "vol_quantile", 0.40)
    w_cap = _f(params, "weight_cap", 0.06)
    min_adv = _f(params, "min_adv_inr", 2.0e7)
    max_spread = _f(params, "max_spread_bps", 200.0)
    w_mom = _f(params, "w_mom", 0.40)
    mom_leg = _i(params, "mom_leg", 120, minimum=40)
    w_ir = _f(params, "w_ir", 0.0)
    ir_leg = _i(params, "ir_leg", 126, minimum=40)
    w_lv = _f(params, "w_lowvol", 0.60)
    ma_leg = _i(params, "ma_leg", 100, minimum=40)
    ds_leg = _i(params, "downside_leg", 60, minimum=20)
    w_ds = _f(params, "w_downside", 0.0)
    below_mult = _f(params, "below_ma_mult", 0.60)
    breadth_hi = _f(params, "breadth_hi", 0.35)
    breadth_w = _f(params, "breadth_tilt", 0.5)
    target_vol = _f(params, "target_vol", 0.14)
    gross_min = _f(params, "gross_min", 0.70)
    gross_max = _f(params, "gross_max", 1.00)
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
        ["adj_close", "tradable_mask", "adv_20d_inr", "vol_20d", "spread_proxy_bps"],
    )
    close = mats["adj_close"]
    tradable = np.nan_to_num(mats["tradable_mask"], nan=0.0) > 0.5
    adv = mats["adv_20d_inr"]
    vol20 = mats["vol_20d"]
    spread = mats["spread_proxy_bps"]
    t_count, n_count = close.shape

    with np.errstate(invalid="ignore", divide="ignore"):
        rets = np.full_like(close, np.nan)
        rets[1:] = close[1:] / close[:-1] - 1.0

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

    def trailing_mom(window, skip=0):
        out = np.full_like(close, np.nan)
        for t in range(window + skip, t_count):
            out[t] = close[t - skip] / close[t - window - skip] - 1.0
        return out

    mom = trailing_mom(mom_leg)

    def trailing_ir(window, skip=5):
        out = np.full_like(close, np.nan)
        for t in range(window + skip, t_count):
            hi = t - skip
            block = rets[hi - window + 1 : hi + 1, :]
            mu = np.nanmean(block, axis=0)
            sd = np.nanstd(block, axis=0)
            with np.errstate(invalid="ignore", divide="ignore"):
                out[t] = np.where(sd > 1e-6, mu / sd, np.nan)
        return out

    ir = trailing_ir(ir_leg)

    ds_vol = np.full_like(close, np.nan)
    for t in range(ds_leg, t_count):
        block = rets[t - ds_leg : t, :]
        neg = np.where(block < 0.0, block, np.nan)
        with np.errstate(invalid="ignore", divide="ignore"):
            ds_vol[t] = np.nanstd(neg, axis=0)

    # Rebalance calendar.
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
    warmup = max(ma_leg, mom_leg, ir_leg) + 7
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
        )
        sp = spread[ridx]
        ok &= ~np.isfinite(sp) | (sp <= max_spread)
        cand = np.flatnonzero(ok)
        if cand.size < max(hold_n, 8):
            continue
        order = np.argsort(-adv[ridx][cand], kind="stable")
        cand = cand[order[:pool]]
        if cand.size < 8:
            continue

        vol_v = vol20[ridx][cand]
        vol_rank = _rank01(vol_v)
        calm = cand[vol_rank <= vol_q]
        if calm.size < hold_n:
            calm = cand[np.argsort(vol_rank, kind="stable")[:hold_n]]
        if calm.size < 5:
            continue

        mom_v = np.where(np.isfinite(mom[ridx][calm]), mom[ridx][calm], -9.9)
        ir_v = np.where(np.isfinite(ir[ridx][calm]), ir[ridx][calm], -9.9)
        ds_v = np.where(np.isfinite(ds_vol[ridx][calm]), ds_vol[ridx][calm], 9.9)
        lv_v = _rank01(-vol20[ridx][calm])

        # Market breadth of the liquid pool (same-day cross-section, causal).
        above = np.isfinite(sma[ridx][cand]) & (close[ridx][cand] > sma[ridx][cand])
        breadth = float(np.mean(above)) if above.size else 0.0

        score = w_lv * lv_v + w_mom * _rank01(mom_v) + w_ir * _rank01(ir_v)
        if w_ds > 0:
            score = score + w_ds * _rank01(-ds_v)
        if breadth < breadth_hi:
            score = score + breadth_w * lv_v

        ranked = calm[np.argsort(-score, kind="stable")]

        calm_set = set(int(p) for p in calm)
        target = []
        for pos in held:
            p = int(pos)
            if p in calm_set and len(target) < hold_n:
                target.append(p)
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

        # Soft trend tilt: below-MA names keep only `below_mult` of their weight.
        ma_row = sma[ridx][sel]
        px_row = close[ridx][sel]
        above_sel = np.isfinite(ma_row) & (px_row > ma_row)
        trend_mult = np.where(above_sel, 1.0, below_mult)
        w = w * trend_mult
        w = w / w.sum()

        w = np.minimum(w, max(w_cap, 1.0 / float(sel.size)))
        w = w / w.sum()

        lo = max(0, ridx - cov_window + 1)
        block = close[lo + 1 : ridx + 1, :][:, sel] / close[lo:ridx, :][:, sel] - 1.0
        block = np.where(np.isfinite(block), block, 0.0)
        if block.shape[0] >= 30 and block.shape[1] >= 2:
            cov = np.atleast_2d(np.cov(block, rowvar=False, ddof=1))
            port_vol = float(np.sqrt(max(float(w @ cov @ w), 1e-12) * _ANN))
            gross = float(np.clip(target_vol / max(port_vol, 1e-6), gross_min, gross_max))
        else:
            gross = gross_max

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
