"""Step 7 candidate (island portfolio_opt): selectable-alpha risk-budget book
with bounded trade episodes.

Why this file
-------------
Steps 1-5 established that the Tier 2 top-5%-trim gate is governed by two
quantities of the *closed-trade* distribution: the per-record mean/sigma (the
"bulk edge") and q, the average return of the luckiest 5% of records measured
in record-sigma units.  Low-volatility risk-budget books gave a decent bulk but
q ~ 0.4-0.9 because individual episodes were allowed to run.

This candidate lets the same risk machinery run on three different selection
edges -- low volatility, medium-term momentum, or short-term reversal -- while
always closing an episode on a profit cap, a stop, or a maximum holding period
and putting the name into a cooldown.  Every closed record is therefore a
complete, bounded episode of similar size, which is the shape the trim gate
rewards; the selection mode decides whether the *bulk* of those records has a
real positive mean.

Causality: momentum/reversal use shifted prices, volatility uses trailing
windows, eligibility is same-day; weights are emitted on month starts.
"""

import numpy as np
import polars as pl

_ANN = 252.0
_EPS = 1e-12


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
    profit_cap = _f(params, "profit_cap", 0.20)
    max_hold = _i(params, "max_hold_days", 63, minimum=5)
    cooldown = _i(params, "cooldown_days", 40, minimum=0)
    target_vol = _f(params, "target_vol", 0.12)
    gross_min = _f(params, "gross_min", 0.30)
    gross_max = _f(params, "gross_max", 1.0)
    vol_floor = _f(params, "vol_floor", 0.012)
    sel_mode = str(params.get("select_mode", "sharpe"))
    ir_window = _i(params, "ir_window", 252, minimum=40)
    ir_skip = _i(params, "ir_skip", 5, minimum=0)
    mom_look = _i(params, "mom_lookback", 126, minimum=20)
    mom_skip = _i(params, "mom_skip", 5, minimum=1)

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
        mom = np.full_like(close, np.nan)
        mom[mom_look:] = close[mom_look - mom_skip : t_count - mom_skip] / close[: t_count - mom_look] - 1.0
        rev = np.full_like(close, np.nan)
        rev[21:] = close[21:] / close[:-21] - 1.0
        rets_d = np.full_like(close, np.nan)
        rets_d[1:] = close[1:] / close[:-1] - 1.0

    # trailing risk-adjusted drift: mean(ret)/std(ret) over the IR window,
    # ending `ir_skip` bars before t so the signal is causally lagged
    ir = np.full_like(close, np.nan)
    for t in range(ir_window + ir_skip, t_count):
        hi = t - ir_skip
        block = rets_d[hi - ir_window + 1 : hi + 1, :]
        mu = np.nanmean(block, axis=0)
        sd = np.nanstd(block, axis=0)
        with np.errstate(invalid="ignore", divide="ignore"):
            ir[t] = np.where(sd > 1e-6, mu / sd, np.nan)

    comp = []
    last_key = None
    for idx, day in enumerate(date_list):
        key = (day.year, day.month)
        if key != last_key:
            comp.append(idx)
            last_key = key
    comp = [idx for idx in comp if idx >= max(window, mom_look) + 2]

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
        if cand.size < hold_n:
            continue
        order = np.argsort(-adv[ridx][cand], kind="stable")
        cand = cand[order[:pool]]
        cand_set = set(int(c) for c in cand)

        if sel_mode == "sharpe":
            key = np.where(np.isfinite(ir[ridx][cand]), ir[ridx][cand], -9.9)
            rank = np.argsort(-key, kind="stable")
        elif sel_mode == "momentum":
            key = np.where(np.isfinite(mom[ridx][cand]), mom[ridx][cand], -9.9)
            rank = np.argsort(-key, kind="stable")
        elif sel_mode == "reversal":
            key = np.where(np.isfinite(rev[ridx][cand]), rev[ridx][cand], 9.9)
            rank = np.argsort(key, kind="stable")
        else:
            rank = np.argsort(vol20[ridx][cand], kind="stable")
        ranked = cand[rank]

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

        if not target:
            continue

        sel = np.array(sorted(target), dtype=np.int64)
        vol_row = vol20[ridx]
        inv = 1.0 / np.maximum(vol_row[sel], vol_floor)
        w = inv / inv.sum()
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
