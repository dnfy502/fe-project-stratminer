"""Synthesis step 1: adaptive-breadth extension of the `ramp20` low-vol/IR sleeve.

Diagnosis of the parent (`t1-ramp20-a60be489db21`)
---------------------------------------------------
The parent is a low-volatility, high information-ratio book with verified base
Sharpe 1.88 / trimmed 1.23, but CAGR is only 10.2% and portfolio *exposure* is
0.33.  Its gross sizing is vol-targeted at 12%, and a 20-name book of names with
``vol_20d <= 1.2%`` has an annualised portfolio vol near 11-13%, i.e. the
vol-target multiplier is almost always clipped at 1.0.  Exposure 0.33 therefore
cannot come from the gross multiplier: it comes from **months in which fewer
than ``hold_n`` names pass the filter**, when the parent `continue`s and holds
100% cash.  So roughly two thirds of the sample the flagship is simply not
invested.

Structural fix (single, well-motivated change)
----------------------------------------------
1. **Adaptive breadth** - instead of requiring exactly ``hold_n`` eligible names
   (all-or-nothing), hold ``min(hold_n, available)`` names as long as at least
   ``min_names`` qualify.  A scarce low-vol month still gets a book; the vol
   target automatically shrinks gross because a 10-name portfolio has a higher
   covariance-implied vol than a 20-name one.  This converts a lumpy
   all-or-nothing exposure into a continuous one without adding a new alpha.
2. **Warm-up honest** - the 200d SMA is only needed by the (disabled) breadth
   gate, so the warm-up is ``max(window, ir_min + ir_skip)`` when the gate is
   off.  The parent wastes 2020 through November; this starts rebalancing once
   120 bars of returns exist.
3. Slightly wider vol ceiling (``vol_hi`` 1.4%/day instead of 1.2%) so the
   candidate pool is not empty in the calmest months, and a higher vol target
   (16% vs 12%) to use the available risk budget instead of hoarding cash.

Everything else - the 252d trailing IR ranking, the 160-name ADV pool, the
trailing-120d covariance vol target, sticky holdings - is inherited unchanged,
so any improvement is attributable to the exposure fix rather than to a new
signal.  All features are trailing; covariance uses returns up to ``ridx``.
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
    window = _i(params, "window", 120, minimum=40)
    pool = _i(params, "pool", 160, minimum=10)
    hold_n = _i(params, "hold_n", 20, minimum=5)
    min_names = _i(params, "min_names", 10, minimum=3)
    w_cap = _f(params, "weight_cap", 0.06)
    min_adv = _f(params, "min_adv_inr", 2.0e7)
    vol_lo = _f(params, "vol_lo", 0.004)
    vol_hi = _f(params, "vol_hi", 0.014)
    stop_loss = _f(params, "stop_loss", 0.20)
    profit_cap = _f(params, "profit_cap", 10.0)
    max_hold = _i(params, "max_hold_days", 2500, minimum=5)
    cooldown = _i(params, "cooldown_days", 0, minimum=0)
    target_vol = _f(params, "target_vol", 0.16)
    gross_min = _f(params, "gross_min", 0.55)
    gross_max = _f(params, "gross_max", 1.0)
    vol_floor = _f(params, "vol_floor", 0.012)
    sel_mode = str(params.get("select_mode", "sharpe"))
    ir_window = _i(params, "ir_window", 252, minimum=40)
    ir_skip = _i(params, "ir_skip", 5, minimum=0)
    mom_look = _i(params, "mom_lookback", 126, minimum=20)
    mom_skip = _i(params, "mom_skip", 5, minimum=1)
    w_mom = _f(params, "w_mom", 0.5)
    w_vol = _f(params, "w_vol", 0.0)
    sma_len = _i(params, "sma_len", 200, minimum=20)
    gate_on = int(params.get("gate_on", 0))
    ir_min = _i(params, "ir_min_window", 80, minimum=40)
    gate_hi = _f(params, "gate_breadth_hi", 0.50)
    gate_lo = _f(params, "gate_breadth_lo", 0.30)
    gate_mid = _f(params, "gate_scale_mid", 0.55)
    gate_low = _f(params, "gate_scale_low", 0.20)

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
        frame, dates, isins, ["adj_close", "tradable_mask", "adv_20d_inr", "vol_20d"]
    )
    close = mats["adj_close"]
    tradable = np.nan_to_num(mats["tradable_mask"], nan=0.0) > 0.5
    adv = mats["adv_20d_inr"]
    vol20 = mats["vol_20d"]
    t_count, n_count = close.shape

    with np.errstate(invalid="ignore", divide="ignore"):
        rets_d = np.full_like(close, np.nan)
        rets_d[1:] = close[1:] / close[:-1] - 1.0
        mom = np.full_like(close, np.nan)
        mom[mom_look:] = (
            close[mom_look - mom_skip : t_count - mom_skip] / close[: t_count - mom_look] - 1.0
        )

    ir = np.full_like(close, np.nan)
    for t in range(ir_min + ir_skip, t_count):
        hi = t - ir_skip
        lo = max(0, hi - ir_window + 1)
        block = rets_d[lo : hi + 1, :]
        mu = np.nanmean(block, axis=0)
        sd = np.nanstd(block, axis=0)
        with np.errstate(invalid="ignore", divide="ignore"):
            ir[t] = np.where(sd > 1e-6, mu / sd, np.nan)

    above = None
    if gate_on:
        valid = np.isfinite(close)
        filled = np.where(valid, close, 0.0)
        csum = np.cumsum(filled, axis=0)
        ccnt = np.cumsum(valid.astype(np.float64), axis=0)
        sma = np.full_like(close, np.nan)
        for t in range(sma_len - 1, t_count):
            lo = t - sma_len + 1
            prev_sum = csum[lo - 1] if lo > 0 else np.zeros(n_count)
            prev_cnt = ccnt[lo - 1] if lo > 0 else np.zeros(n_count)
            num = csum[t] - prev_sum
            den = ccnt[t] - prev_cnt
            with np.errstate(invalid="ignore", divide="ignore"):
                sma[t] = np.where(den >= sma_len * 0.9, num / np.maximum(den, 1.0), np.nan)
        above = np.isfinite(sma) & np.isfinite(close) & (close > sma)

    comp = []
    last_key = None
    for idx, day in enumerate(date_list):
        key = (day.year, day.month)
        if key != last_key:
            comp.append(idx)
            last_key = key
    warmup = max(window, ir_min + ir_skip)
    if gate_on:
        warmup = max(warmup, sma_len)
    comp = [idx for idx in comp if idx >= warmup + 2]

    rows = []
    entry_t = {}
    entry_px = {}
    cooldown_until = {}

    for ridx in comp:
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
        if cand.size < min_names:
            continue
        order = np.argsort(-adv[ridx][cand], kind="stable")
        cand = cand[order[:pool]]
        cand_set = set(int(c) for c in cand)

        ir_v = np.where(np.isfinite(ir[ridx][cand]), ir[ridx][cand], -9.9)
        mom_v = np.where(np.isfinite(mom[ridx][cand]), mom[ridx][cand], -9.9)
        vol_v = np.where(np.isfinite(vol20[ridx][cand]), vol20[ridx][cand], 9.9)
        if sel_mode == "sharpe":
            score = _rank01(ir_v)
        elif sel_mode == "momentum":
            score = _rank01(mom_v)
        else:
            score = _rank01(ir_v) + w_mom * _rank01(mom_v)
        if w_vol > 0:
            score = score - w_vol * _rank01(vol_v)
        ranked = cand[np.argsort(-score, kind="stable")]

        kept = []
        for pos in list(entry_t.keys()):
            px = close[ridx, pos]
            if pos not in cand_set or not bool(tradable[ridx, pos]) or not np.isfinite(px):
                entry_t.pop(pos, None)
                entry_px.pop(pos, None)
                continue
            gain = px / entry_px[pos] - 1.0
            age = ridx - entry_t[pos]
            if gain >= profit_cap or gain <= -stop_loss or age >= max_hold:
                entry_t.pop(pos, None)
                entry_px.pop(pos, None)
                if cooldown > 0:
                    cooldown_until[pos] = ridx + cooldown
            else:
                kept.append(pos)

        target = list(kept)
        for pos in ranked:
            if len(target) >= hold_n:
                break
            p = int(pos)
            if p in entry_t:
                continue
            if cooldown_until.get(p, -1) > ridx:
                continue
            target.append(p)
            entry_t[p] = ridx
            entry_px[p] = float(close[ridx, p])

        if len(target) < min_names:
            continue

        sel = np.array(sorted(target), dtype=np.int64)
        vol_row = vol20[ridx]
        inv = 1.0 / np.maximum(vol_row[sel], vol_floor)
        w = inv / inv.sum()
        w = np.minimum(w, max(w_cap, 1.0 / float(sel.size)))
        w = w / w.sum()

        lo = max(0, ridx - window + 1)
        block = close[lo + 1 : ridx + 1, :][:, sel] / close[lo:ridx, :][:, sel] - 1.0
        block = np.where(np.isfinite(block), block, 0.0)
        if block.shape[0] >= 30 and block.shape[1] >= 2:
            cov = np.atleast_2d(np.cov(block, rowvar=False, ddof=1))
            port_vol = float(np.sqrt(max(float(w @ cov @ w), 1e-12) * _ANN))
            gross = float(np.clip(target_vol / max(port_vol, 1e-6), gross_min, gross_max))
        else:
            gross = 1.0
        gross *= 0.98

        if gate_on and above is not None:
            breadth = float(np.nanmean(above[ridx][cand]))
            if breadth < gate_lo:
                gross *= gate_low
            elif breadth < gate_hi:
                gross *= gate_mid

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
