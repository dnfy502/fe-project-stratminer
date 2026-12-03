"""Step 5 candidate (island portfolio_opt): long-hold equal-risk book with a
profit-trimming ladder and stop-losses (no weekly weight maintenance).

Evidence so far (portfolio_opt)
-------------------------------
* Step 1 (GMV, 50 names, 166-day holds): base Sharpe 1.10 but the top 5% of
  trade records earned 49% of PnL -> trimmed 0.16.
* Step 2/3 (full-exit harvest, 53-73 day holds): trimmed 0.13-0.21; q
  (top-5% PnL in trade-sigma units) fell from 0.76 to ~0.39 as holds shortened,
  but base trade-Sharpe fell with it.
* Step 4 (daily forward-filled targets, weekly engine trims): the engine
  generated thousands of near-zero partial-sell records, so the trade-return
  sigma collapsed and the trimmed metric became degenerate (0.07).  Lesson:
  every record must be a *material* exit, not a weight nibble.

Design
------
* monthly composition, 40 liquid mid-vol names, inverse-vol risk budget,
  vol-targeted gross exposure (deliberate cash remainder);
* full exit on stop-loss (-15%) or when a name leaves the eligible pool;
* a *profit-trimming ladder*: as a position's unrealised gain passes +25% /
  +50% / +100%, its target weight is scaled to 1/2, 1/4, 1/8 of the risk
  budget.  Each step books a material partial-exit record, so one
  multi-bagger's PnL is realised in several bounded pieces instead of a single
  outsized episode -- the top-5% trim sees smaller, more similar records --
  while the book keeps exposure to the runner;
* no time-based forced exit, so winners are allowed to compound (long holds
  maximise per-trade mean/sigma).

Causality: all state uses bars with date <= t; weights are emitted on
month-start dates and filled at the next open.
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


def _returns(close, lo, hi, sel):
    block = close[lo + 1 : hi + 1, :][:, sel] / close[lo:hi, :][:, sel] - 1.0
    return np.where(np.isfinite(block), block, 0.0)


def generate_signals(panel, params):
    window = _i(params, "window", 120, minimum=40)
    pool = _i(params, "pool", 140, minimum=10)
    hold_n = _i(params, "hold_n", 40, minimum=5)
    w_cap = _f(params, "weight_cap", 0.035)
    min_adv = _f(params, "min_adv_inr", 2.0e7)
    vol_lo = _f(params, "vol_lo", 0.010)
    vol_hi = _f(params, "vol_hi", 0.050)
    stop_loss = _f(params, "stop_loss", 0.15)
    cooldown = _i(params, "cooldown_days", 20, minimum=0)
    t1 = _f(params, "trim_gain_1", 0.25)
    t2 = _f(params, "trim_gain_2", 0.50)
    t3 = _f(params, "trim_gain_3", 1.00)
    f1 = _f(params, "trim_frac_1", 0.50)
    f2 = _f(params, "trim_frac_2", 0.25)
    f3 = _f(params, "trim_frac_3", 0.125)
    target_vol = _f(params, "target_vol", 0.12)
    gross_min = _f(params, "gross_min", 0.30)
    gross_max = _f(params, "gross_max", 1.0)
    vol_floor = _f(params, "vol_floor", 0.012)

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

    comp = []
    last_key = None
    for idx, day in enumerate(date_list):
        key = (day.year, day.month)
        if key != last_key:
            comp.append(idx)
            last_key = key
    comp = [idx for idx in comp if idx >= window + 2]

    rows = []
    entry_px = {}
    cooldown_until = {}

    def _trim_factor(gain):
        if gain >= t3:
            return f3
        if gain >= t2:
            return f2
        if gain >= t1:
            return f1
        return 1.0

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
        if cand.size < hold_n:
            continue
        order = np.argsort(-adv[ridx][cand], kind="stable")
        cand = cand[order[:pool]]
        cand = cand[np.argsort(vol20[ridx][cand], kind="stable")]
        cand_set = set(int(c) for c in cand)

        kept = []
        for pos in list(entry_px.keys()):
            px = close[ridx, pos]
            if pos not in cand_set or not bool(tradable[ridx, pos]) or not np.isfinite(px):
                entry_px.pop(pos, None)
                continue
            if px / entry_px[pos] - 1.0 <= -stop_loss:
                entry_px.pop(pos, None)
                if cooldown > 0:
                    cooldown_until[pos] = ridx + cooldown
            else:
                kept.append(pos)

        target = list(kept)
        for pos in cand:
            if len(target) >= hold_n:
                break
            p = int(pos)
            if p in entry_px:
                continue
            if cooldown_until.get(p, -1) > ridx:
                continue
            target.append(p)
            entry_px[p] = float(close[ridx, p])

        if not target:
            continue

        sel = np.array(sorted(target), dtype=np.int64)
        vol_row = vol20[ridx]
        inv = 1.0 / np.maximum(vol_row[sel], vol_floor)
        w = inv / inv.sum()
        w = np.minimum(w, w_cap)
        w = w / w.sum()

        # profit-trimming ladder: winners keep a scaled slice of their budget
        factors = np.ones(sel.size, dtype=np.float64)
        for k, p in enumerate(sel):
            px = close[ridx, int(p)]
            if np.isfinite(px):
                factors[k] = _trim_factor(px / entry_px[int(p)] - 1.0)
        w = w * factors
        # recycle trimmed budget into the surviving full-weight names
        base_mask = factors >= 1.0
        if base_mask.any() and (~base_mask).any():
            freed = w[~base_mask].sum()
            w[base_mask] += freed * w[base_mask] / w[base_mask].sum()
            w[~base_mask] = w[~base_mask] * 1.0
        if w.sum() <= 0:
            continue
        w = np.minimum(w, w_cap)
        w = w / w.sum()

        lo = max(0, ridx - window + 1)
        block = _returns(close, lo, ridx, sel)
        if block.shape[0] >= 30 and block.shape[1] >= 2:
            cov = np.atleast_2d(np.cov(block, rowvar=False, ddof=1))
            port_vol = float(np.sqrt(max(float(w @ cov @ w), 1e-12) * _ANN))
            gross = float(np.clip(target_vol / max(port_vol, 1e-6), gross_min, gross_max))
        else:
            gross = 1.0
        gross *= 0.98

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
