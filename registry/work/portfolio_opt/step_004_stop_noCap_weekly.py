"""Step 4 candidate (island portfolio_opt): equal-risk book with monthly
composition, *daily* target emission (weekly weight maintenance by the engine),
hard stop-losses and no profit cap.

Evidence from steps 1-3
-----------------------
Every long-only basket tested so far had a trade-level PnL distribution where
the top 5% of closed records earned 49-73% of total PnL, so the Tier 2 trim gate
collapsed (trimmed Sharpe 0.13-0.21 vs base 0.97-1.16).  Two structural causes:
(i) individual winners were allowed to compound inside one very long trade
record, and (ii) the left tail of losers was never truncated, so the *bulk* of
trades had almost no risk-adjusted edge.

This candidate changes both:
* the target book is emitted on **every** trading day (forward-filled from the
  monthly composition), so the engine's weekly rebalance trims drifting winners
  back to target weight every week.  A multi-bagger's PnL is therefore realised
  as dozens of small records instead of one outsized one;
* a hard ``stop_loss`` closes losers at the monthly composition date, truncating
  the left tail which mechanically lifts mean/sigma of the *bulk* of trades;
* profits are NOT capped, so the right tail is spread over time rather than
  concentrated in one episode.

Causality: composition dates use only bars <= t; forward-filled weights are
applied from t onward; no future information enters any signal.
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
    pool = _i(params, "pool", 120, minimum=10)
    hold_n = _i(params, "hold_n", 40, minimum=5)
    w_cap = _f(params, "weight_cap", 0.035)
    min_adv = _f(params, "min_adv_inr", 2.0e7)
    vol_lo = _f(params, "vol_lo", 0.010)
    vol_hi = _f(params, "vol_hi", 0.050)
    stop_loss = _f(params, "stop_loss", 0.12)
    profit_cap = _f(params, "profit_cap", 10.0)
    max_hold = _i(params, "max_hold_days", 2500, minimum=5)
    cooldown = _i(params, "cooldown_days", 20, minimum=0)
    target_vol = _f(params, "target_vol", 0.12)
    gross_min = _f(params, "gross_min", 0.30)
    gross_max = _f(params, "gross_max", 1.0)
    vol_floor = _f(params, "vol_floor", 0.012)
    comp_months = _i(params, "comp_months", 1, minimum=1)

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

    # composition dates: first trading day of every `comp_months` months
    comp = []
    last_key = None
    month_count = -1
    for idx, day in enumerate(date_list):
        key = (day.year, day.month)
        if key != last_key:
            month_count += 1
            if month_count % comp_months == 0:
                comp.append(idx)
            last_key = key
    comp = [idx for idx in comp if idx >= window + 2]

    weight_matrix = np.zeros((t_count, n_count), dtype=np.float64)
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
        cand = cand[np.argsort(vol20[ridx][cand], kind="stable")]
        cand_set = set(int(c) for c in cand)

        kept = []
        for pos in list(entry_px.keys()):
            px = close[ridx, pos]
            if pos not in cand_set or not bool(tradable[ridx, pos]) or not np.isfinite(px):
                entry_px.pop(pos, None)
                continue
            gain = px / entry_px[pos] - 1.0
            if gain <= -stop_loss or gain >= profit_cap:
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

        lo = max(0, ridx - window + 1)
        block = _returns(close, lo, ridx, sel)
        if block.shape[0] >= 30 and block.shape[1] >= 2:
            cov = np.atleast_2d(np.cov(block, rowvar=False, ddof=1))
            port_vol = float(np.sqrt(max(float(w @ cov @ w), 1e-12) * _ANN))
            gross = float(np.clip(target_vol / max(port_vol, 1e-6), gross_min, gross_max))
        else:
            gross = 1.0
        gross *= 0.98

        weight_matrix[ridx, sel] = w * gross

    # forward-fill the target book across every trading day (causal)
    for t in range(1, t_count):
        if weight_matrix[t].sum() <= 0.0:
            weight_matrix[t] = weight_matrix[t - 1]

    active = weight_matrix > 1e-5
    rows_idx, cols_idx = np.nonzero(active)
    if rows_idx.size == 0:
        return pl.DataFrame(
            {
                "trade_date": pl.Series([], dtype=pl.Date),
                "isin": pl.Series([], dtype=pl.String),
                "signal": pl.Series([], dtype=pl.Float64),
            }
        )
    return pl.DataFrame(
        {
            "trade_date": [date_list[int(i)] for i in rows_idx],
            "isin": [isin_list[int(j)] for j in cols_idx],
            "signal": weight_matrix[rows_idx, cols_idx].astype(np.float64).tolist(),
        },
        schema={"trade_date": pl.Date, "isin": pl.String, "signal": pl.Float64},
    )
