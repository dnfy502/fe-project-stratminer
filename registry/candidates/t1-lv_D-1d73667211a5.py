"""Step 10 candidate (island portfolio_opt): flexible cross-sectional
risk-adjusted-drift book, used to calibrate the holding horizon, concentration
and episode-bounding rules that maximise the *surviving-record* information
ratio required by the Tier 2 top-5%-trim gate.

Selection options (all causal, estimated only on bars <= t - skip):
  * ``sharpe``  -- trailing mean/std of daily returns (the direct estimate of
    the quantity the trim gate measures);
  * ``momentum`` -- trailing total return over ``mom_lookback``;
  * ``combo``   -- rank average of the two (robustness to either single factor).

Episodes are closed by a profit cap, a stop, a maximum holding period or
leaving the eligible pool, each with a cooldown, so the closed-trade
distribution stays bounded.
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


def _rank01(values):
    """Cross-sectional percentile rank in [0, 1], NaNs pushed to the bottom."""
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
    hold_n = _i(params, "hold_n", 30, minimum=5)
    w_cap = _f(params, "weight_cap", 0.05)
    min_adv = _f(params, "min_adv_inr", 2.0e7)
    vol_lo = _f(params, "vol_lo", 0.008)
    vol_hi = _f(params, "vol_hi", 0.050)
    stop_loss = _f(params, "stop_loss", 0.15)
    profit_cap = _f(params, "profit_cap", 0.30)
    max_hold = _i(params, "max_hold_days", 126, minimum=5)
    cooldown = _i(params, "cooldown_days", 30, minimum=0)
    target_vol = _f(params, "target_vol", 0.12)
    gross_min = _f(params, "gross_min", 0.30)
    gross_max = _f(params, "gross_max", 1.0)
    vol_floor = _f(params, "vol_floor", 0.012)
    sel_mode = str(params.get("select_mode", "sharpe"))
    ir_window = _i(params, "ir_window", 252, minimum=40)
    ir_skip = _i(params, "ir_skip", 5, minimum=0)
    mom_look = _i(params, "mom_lookback", 126, minimum=20)
    mom_skip = _i(params, "mom_skip", 5, minimum=1)
    w_mom = _f(params, "w_mom", 0.5)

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
    comp = [idx for idx in comp if idx >= max(window, ir_window + ir_skip, mom_look) + 2]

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

        ir_v = np.where(np.isfinite(ir[ridx][cand]), ir[ridx][cand], -9.9)
        mom_v = np.where(np.isfinite(mom[ridx][cand]), mom[ridx][cand], -9.9)
        if sel_mode == "sharpe":
            score = _rank01(ir_v)
        elif sel_mode == "momentum":
            score = _rank01(mom_v)
        else:
            score = _rank01(ir_v) + w_mom * _rank01(mom_v)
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
