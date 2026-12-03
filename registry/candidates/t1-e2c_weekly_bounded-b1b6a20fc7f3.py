"""Step 6: weekly episode-bounded core with daily target-weight emission.

What step 5 proved and what it got wrong
----------------------------------------
The episode-bounded low-vol IR core was the first book to make money in 2022
(+1.1%) and the first to pass DSR (0.957).  But it was sampled monthly, so its
ex-ante volatility target only re-estimated gross exposure on the first trading
day of April 2020 - after the COVID gap.  2020 printed -3.1% with a -27.7%
drawdown, and the top-5% trim gate still failed (1.09 -> 0.35) because a
minority of momentum episodes carried most of the P&L.

Fixes in this step
------------------
1. **Daily target-weight emission.**  The candidate now makes an internal
   decision every week (Monday-aligned) and emits the resulting target vector
   on *every* trading day until the next decision.  Any engine rebalance
   frequency can therefore consume it without null-score liquidations; the
   engine's deadband still suppresses micro rebalances.
2. **Faster crash brake.**  Weekly vol targeting cuts gross as soon as realised
   covariance vol spikes, and a 10-day market return below -7% halves gross for
   the next week.  March 2020 is de-risked inside two weeks instead of two
   months, without a directional SMA bet that whipsaws in 2022.
3. **Tighter episode bounds.**  +20% profit cap, -10% stop, 90-day max hold,
   15-day cooldown, 30 names.  More, smaller episodes: the explicit goal is a
   trade distribution whose top 5% is not the whole edge.

Selection stays the broad low-vol information-ratio core (252d IR, skip 5d,
plus 126d momentum and 52w-high proximity), inverse-vol weighted, capped 5%.

Causality: all windows trail over ("isin"); market aggregates are same-day
over ("trade_date"); target weights are carried forward only, never backward.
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


def _trailing_ir(rets, window, skip):
    out = np.full(rets.shape, np.nan)
    for t in range(window + skip, rets.shape[0]):
        hi = t - skip
        block = rets[hi - window + 1 : hi + 1, :]
        mu = np.nanmean(block, axis=0)
        sd = np.nanstd(block, axis=0)
        with np.errstate(invalid="ignore", divide="ignore"):
            out[t] = np.where(sd > 1e-6, mu / sd, np.nan)
    return out


def generate_signals(panel, params):
    pool = _i(params, "pool", 240, minimum=20)
    hold_n = _i(params, "hold_n", 30, minimum=5)
    w_cap = _f(params, "weight_cap", 0.05)
    min_adv = _f(params, "min_adv_inr", 2.0e7)
    max_spread = _f(params, "max_spread_bps", 250.0)
    vol_lo = _f(params, "vol_lo", 0.008)
    vol_hi = _f(params, "vol_hi", 0.050)

    ir_window = _i(params, "ir_window", 252, minimum=60)
    ir_skip = _i(params, "ir_skip", 5, minimum=0)
    mom_look = _i(params, "mom_lookback", 126, minimum=20)
    mom_skip = _i(params, "mom_skip", 5, minimum=1)
    w_mom = _f(params, "w_mom", 0.25)
    w_high = _f(params, "w_high", 0.15)

    stop_loss = _f(params, "stop_loss", 0.10)
    profit_cap = _f(params, "profit_cap", 0.20)
    max_hold = _i(params, "max_hold_days", 90, minimum=10)
    cooldown = _i(params, "cooldown_days", 15, minimum=0)

    target_vol = _f(params, "target_vol", 0.12)
    gross_min = _f(params, "gross_min", 0.35)
    gross_max = _f(params, "gross_max", 0.98)
    vol_floor = _f(params, "vol_floor", 0.010)
    cov_window = _i(params, "cov_window", 120, minimum=40)
    crash_thr = _f(params, "crash_thr", -0.07)
    crash_scale = _f(params, "crash_scale", 0.55)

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
        mom = np.full_like(close, np.nan)
        if t_count > mom_look:
            mom[mom_look:] = (
                close[mom_look - mom_skip : t_count - mom_skip, :]
                / close[: t_count - mom_look, :]
                - 1.0
            )
        high252 = np.full_like(close, np.nan)
        for t in range(150, t_count):
            lo = max(0, t - 251)
            block = close[lo : t + 1, :]
            with np.errstate(invalid="ignore"):
                high252[t] = np.nanmax(block, axis=0)

    ir = _trailing_ir(rets, ir_window, ir_skip)

    # weekly decision calendar, aligned to ISO weeks
    comp = []
    last_key = None
    for idx, day in enumerate(date_list):
        key = day.isocalendar()[:2]
        if key != last_key:
            comp.append(idx)
            last_key = key
    warmup = max(ir_window + ir_skip, mom_look) + 2
    comp = [idx for idx in comp if idx >= warmup]
    comp_set = set(comp)

    mkt = np.nanmean(rets, axis=1)
    mkt10 = np.full(t_count, np.nan)
    for t in range(10, t_count):
        blk = mkt[t - 9 : t + 1]
        if np.isfinite(blk).sum() >= 8:
            mkt10[t] = np.nansum(blk)

    rows = []
    entry_t = {}
    entry_px = {}
    cooldown_until = {}
    current = {}

    for ridx in range(t_count):
        if ridx in comp_set:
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
            sp = spread[ridx]
            ok &= ~np.isfinite(sp) | (sp <= max_spread)
            cand = np.flatnonzero(ok)

            if cand.size >= max(hold_n, 10):
                order = np.argsort(-adv[ridx][cand], kind="stable")
                cand = cand[order[:pool]]
                cand_set = set(int(c) for c in cand)

                ir_v = np.where(np.isfinite(ir[ridx][cand]), ir[ridx][cand], -9.9)
                mom_v = np.where(np.isfinite(mom[ridx][cand]), mom[ridx][cand], -9.9)
                high_v = np.where(
                    np.isfinite(high252[ridx][cand]) & (high252[ridx][cand] > 0.0),
                    close[ridx][cand] / high252[ridx][cand] - 1.0,
                    -9.9,
                )
                score = (
                    _rank01(ir_v)
                    + w_mom * _rank01(mom_v)
                    + w_high * _rank01(high_v)
                )
                ranked = cand[np.argsort(-score, kind="stable")]

                kept = []
                for pos in list(entry_t.keys()):
                    px = close[ridx, pos]
                    if (
                        pos not in cand_set
                        or not bool(tradable[ridx, pos])
                        or not np.isfinite(px)
                    ):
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

                if target:
                    sel = np.array(sorted(target), dtype=np.int64)
                    inv = 1.0 / np.maximum(vol20[ridx][sel], vol_floor)
                    w = inv / inv.sum()
                    w = np.minimum(w, max(w_cap, 1.0 / float(sel.size)))
                    w = w / w.sum()

                    lo = max(0, ridx - cov_window + 1)
                    block = (
                        close[lo + 1 : ridx + 1, :][:, sel]
                        / close[lo:ridx, :][:, sel]
                        - 1.0
                    )
                    block = np.where(np.isfinite(block), block, 0.0)
                    if block.shape[0] >= 30 and block.shape[1] >= 2:
                        cov = np.atleast_2d(np.cov(block, rowvar=False, ddof=1))
                        port_vol = float(
                            np.sqrt(max(float(w @ cov @ w), 1e-12) * _ANN)
                        )
                        gross = float(
                            np.clip(
                                target_vol / max(port_vol, 1e-6), gross_min, gross_max
                            )
                        )
                    else:
                        gross = gross_max
                    if np.isfinite(mkt10[ridx]) and mkt10[ridx] < crash_thr:
                        gross *= crash_scale
                    current = {
                        isin_list[int(p)]: float(wi * gross)
                        for p, wi in zip(sel, w)
                    }

        # emit the current target vector every trading day (carry forward)
        if current:
            day = date_list[ridx]
            for isin, weight in current.items():
                if weight > 1e-5:
                    rows.append((day, isin, weight))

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
