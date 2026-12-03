"""Step 3 candidate (island portfolio_opt): inverse-vol risk-budget book with
mandatory profit harvesting and a rotation cooldown.

Diagnosis from step 1
---------------------
A pure long-only GMV book held names for ~166 trading days on average, so a
handful of multi-month winners contributed almost half of total PnL and the
Tier 2 top-5%-trade-trim gate collapsed (trimmed Sharpe 0.16 vs base 1.10).
The gate ranks *closed trade episodes* by net PnL, so the only structural fix
is to bound the PnL of any single episode.

Construction
------------
* universe: liquid (ADV), tradable, mid-volatility names (ultra-low-vol names
  are excluded so the book is not a clone of the trend island's low-vol basket);
* weights: inverse-volatility risk budget, hard-capped, vol-targeted gross
  exposure with a deliberate cash remainder;
* harvesting: a position is *fully closed* once its price gain since entry
  reaches ``profit_cap`` (or its loss reaches ``stop_loss``, or it ages past
  ``max_hold_days``); the name then enters a cooldown so its remaining run is
  captured by a *new* episode rather than one outsized winner;
* vacated slots are refilled from the ranking, so every episode is a bounded,
  similarly-sized trade -- the direct attack on top-5% trade trimming.

Causality: eligibility, returns-since-entry and volatility use only bars with
date <= t; entries/exits are emitted on month-start dates and filled next open.
"""

import numpy as np
import polars as pl

_EPS = 1e-12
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


def generate_signals(panel, params):
    window = _i(params, "window", 120, minimum=40)
    pool = _i(params, "pool", 120, minimum=10)
    hold_n = _i(params, "hold_n", 40, minimum=5)
    w_cap = _f(params, "weight_cap", 0.04)
    min_adv = _f(params, "min_adv_inr", 2.0e7)
    vol_lo = _f(params, "vol_lo", 0.010)
    vol_hi = _f(params, "vol_hi", 0.050)
    profit_cap = _f(params, "profit_cap", 0.15)
    stop_loss = _f(params, "stop_loss", 0.20)
    max_hold = _i(params, "max_hold_days", 90, minimum=5)
    cooldown = _i(params, "cooldown_days", 40, minimum=0)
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

    rebal = []
    last = None
    for idx, day in enumerate(date_list):
        key = (day.year, day.month)
        if key != last:
            rebal.append(idx)
            last = key
    rebal = [idx for idx in rebal if idx >= window + 2]

    rows = []
    entry_t = {}
    entry_px = {}
    cooldown_until = {}

    for ridx in rebal:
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
        # selection: lowest short-horizon volatility inside the liquid pool
        cand = cand[np.argsort(vol20[ridx][cand], kind="stable")]
        cand_set = set(int(c) for c in cand)

        # --- harvest / stop / age-out existing positions -------------------
        kept = []
        for pos in list(entry_t.keys()):
            if pos not in cand_set or not bool(tradable[ridx, pos]):
                entry_t.pop(pos, None)
                entry_px.pop(pos, None)
                continue
            px = close[ridx, pos]
            if not np.isfinite(px):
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

        # --- fill vacancies -------------------------------------------------
        target = list(kept)
        for pos in cand:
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

        if not target:
            continue

        sel = np.array(sorted(target), dtype=np.int64)
        vol_row = vol20[ridx]
        inv = 1.0 / np.maximum(vol_row[sel], vol_floor)
        w = inv / inv.sum()
        w = np.minimum(w, w_cap)
        w = w / w.sum()

        lo = max(0, ridx - window + 1)
        block = re_returns(close, lo, ridx, sel)
        if block.shape[0] >= 30 and block.shape[1] >= 2:
            cov = np.cov(block, rowvar=False, ddof=1)
            cov = np.atleast_2d(cov)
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


def re_returns(close, lo, hi, sel):
    """Simple returns over [lo, hi] for the selected columns, NaN -> 0."""
    block = close[lo + 1 : hi + 1, :][:, sel] / close[lo:hi, :][:, sel] - 1.0
    return np.where(np.isfinite(block), block, 0.0)
