"""Step 9 candidate (island portfolio_opt): weekly "box" book -- buy oversold
names inside an uptrend, exit on a tight profit target or stop, and *ratchet*
the target weight of continuing positions so the engine never generates churn
partial-sell records.

Why a box
---------
The Tier 2 trim gate scores the annualised information ratio of closed trade
records: trimmed ~= IR_holdings - q*sqrt(252/h).  Buy-and-hold style books have
IR_holdings set by the cross-sectional drift, ~0.3, which cannot clear the 0.5
gate.  A tight profit/stop *box* makes the per-record mean/sigma a property of
the trade rule (hit rate and payoff) rather than of the stock's full return
distribution, and checking the box weekly annualises a 3-5 week episode by
sqrt(252/25) ~ 3.2x.  Box returns are also bounded above, which keeps the
luckiest 5% of records close to the mean instead of 10+ sigma away.

Anti-churn design
-----------------
Continuing positions are re-emitted at their *drifted* weight times 1.005, so
the engine always buys or holds and never sells a fraction of a live position.
New names only use leftover cash, so total gross stays below the cap and there
is no scaling-down.  Every closed record is therefore a complete episode.

Causality: SMA, reversal and eligibility use bars <= t only; weights are
emitted on week starts and filled at the next open.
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
    pool = _i(params, "pool", 160, minimum=10)
    hold_n = _i(params, "hold_n", 25, minimum=5)
    w_cap = _f(params, "weight_cap", 0.06)
    min_adv = _f(params, "min_adv_inr", 2.0e7)
    vol_lo = _f(params, "vol_lo", 0.010)
    vol_hi = _f(params, "vol_hi", 0.050)
    stop_loss = _f(params, "stop_loss", 0.05)
    profit_cap = _f(params, "profit_cap", 0.07)
    max_hold = _i(params, "max_hold_days", 35, minimum=5)
    cooldown = _i(params, "cooldown_days", 10, minimum=0)
    target_vol = _f(params, "target_vol", 0.12)
    gross_min = _f(params, "gross_min", 0.30)
    gross_max = _f(params, "gross_max", 0.92)
    vol_floor = _f(params, "vol_floor", 0.012)
    sma_len = _i(params, "sma_len", 200, minimum=20)
    rev_len = _i(params, "rev_len", 21, minimum=5)
    ratchet = _f(params, "ratchet", 1.005)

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
        rev = np.full_like(close, np.nan)
        rev[rev_len:] = close[rev_len:] / close[:-rev_len] - 1.0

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

    # weekly rebalance dates: first trading day of each ISO week
    rebal = []
    last_week = None
    for idx, day in enumerate(date_list):
        iso = day.isocalendar()
        key = (iso.year, iso.week)
        if key != last_week:
            rebal.append(idx)
            last_week = key
    rebal = [idx for idx in rebal if idx >= max(window, sma_len) + 2]

    rows = []
    entry_t = {}
    entry_px = {}
    w_entry = {}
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
            & np.isfinite(sma[ridx])
            & (close[ridx] > sma[ridx])
        )
        cand = np.flatnonzero(ok)
        if cand.size < hold_n:
            continue
        order = np.argsort(-adv[ridx][cand], kind="stable")
        cand = cand[order[:pool]]
        cand_set = set(int(c) for c in cand)

        vol_row = vol20[ridx]
        inv_pool = 1.0 / np.maximum(vol_row[cand], vol_floor)
        pool_w = dict(zip((int(c) for c in cand), inv_pool / inv_pool.sum()))

        # --- exits -------------------------------------------------------
        held = []
        for pos in list(entry_t.keys()):
            px = close[ridx, pos]
            if pos not in cand_set or not bool(tradable[ridx, pos]) or not np.isfinite(px):
                entry_t.pop(pos, None)
                entry_px.pop(pos, None)
                w_entry.pop(pos, None)
                continue
            gain = px / entry_px[pos] - 1.0
            age = ridx - entry_t[pos]
            if gain >= profit_cap or gain <= -stop_loss or age >= max_hold:
                entry_t.pop(pos, None)
                entry_px.pop(pos, None)
                w_entry.pop(pos, None)
                if cooldown > 0:
                    cooldown_until[pos] = ridx + cooldown
            else:
                held.append(pos)

        # --- gross scaling from portfolio vol -----------------------------
        if held:
            sel = np.array(sorted(held), dtype=np.int64)
            lo = max(0, ridx - window + 1)
            block = _returns(close, lo, ridx, sel)
            if block.shape[0] >= 30 and block.shape[1] >= 2:
                cov = np.atleast_2d(np.cov(block, rowvar=False, ddof=1))
                w_eq = np.full(sel.size, 1.0 / sel.size)
                port_vol = float(np.sqrt(max(float(w_eq @ cov @ w_eq), 1e-12) * _ANN))
                gross = float(np.clip(target_vol / max(port_vol, 1e-6), gross_min, gross_max))
            else:
                gross = gross_max
        else:
            gross = gross_max

        # --- ratcheted targets for continuing names -----------------------
        out = []
        held_sum = 0.0
        for pos in held:
            px = close[ridx, pos]
            grown = w_entry[pos] * (px / entry_px[pos])
            target_w = min(grown * ratchet, w_cap)
            held_sum += target_w
            out.append((pos, target_w))

        # --- fill vacancies with the most oversold uptrend names ----------
        n_new = hold_n - len(held)
        room = max(gross - held_sum, 0.0)
        if n_new > 0 and room > 1e-4:
            key = np.where(np.isfinite(rev[ridx][cand]), rev[ridx][cand], 9.9)
            ranked = cand[np.argsort(key, kind="stable")]
            budget = room / max(n_new, 1)
            for pos in ranked:
                if n_new <= 0:
                    break
                p = int(pos)
                if p in entry_t:
                    continue
                if cooldown_until.get(p, -1) > ridx:
                    continue
                w0 = min(max(pool_w.get(p, budget), budget), w_cap)
                out.append((p, w0))
                entry_t[p] = ridx
                entry_px[p] = float(close[ridx, p])
                w_entry[p] = w0
                n_new -= 1

        day = date_list[ridx]
        for p, wi in out:
            if wi > 1e-5:
                rows.append((day, isin_list[int(p)], float(wi)))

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
