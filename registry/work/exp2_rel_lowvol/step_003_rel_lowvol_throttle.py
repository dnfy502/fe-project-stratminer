"""Step 3 (island exp2_rel_lowvol): relative low-vol + relative market-vol throttle.

Diagnosis so far (strict 2019-warmed experiment)
------------------------------------------------
* `rlv_ir_core_v1`  : 85% exposure, Sharpe 1.11, 2020 ~flat but MaxDD -35.8%.
* `rlv_trend24_v1`  : 95% exposure, Sharpe 0.99, MaxDD -33.7%.
* exp1 broad low-vol basket re-run on exp2: Sharpe 1.33, but exposure 98% and
  MaxDD -36.8% - on the strict experiment there is no 130-bar warm-up crutch,
  so the book is fully invested straight into the Feb-Mar 2020 collapse.
* weekly rebalancing only doubles turnover (9.1x) and does not fix the DD.

The binding constraint is therefore *not* stock selection but **when the whole
market's risk is elevated**.  A hard *absolute* vol cutoff is forbidden (and is
what made ramp20 dormant), so the throttle here is purely **relative**: the
20d realised volatility of the equal-weighted liquid universe divided by its
own trailing 1-year median.  That ratio is unit-free and regime-adaptive.

Sizing
------
    throttle = clip(1.55 - 0.55 * vol_ratio, 0.72, 1.00)
    gross    = clip(target_vol / port_vol_90d, 0.55, 1.00) * throttle
    gross    = clip(gross, 0.50, 1.00)

In calm tape (ratio ~1) gross is ~1.0 and the book is 90-100% invested.  Only a
genuine panic (ratio > 2x its own norm) pulls gross toward 0.5-0.6, and only for
the 1-2 monthly rebalances that the panic lasts - never a multi-year dormancy.

Selection stays inside the charter: calmest 35% by `vol_20d` *rank*, ranked by a
low-vol / 120d momentum / 126d IR blend, 20 inverse-vol names capped at 7.5%,
soft 0.65x weight for names below their 100d SMA.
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
    hold_n = _i(params, "hold_n", 20, minimum=5)
    vol_q = _f(params, "vol_quantile", 0.35)
    w_cap = _f(params, "weight_cap", 0.075)
    min_adv = _f(params, "min_adv_inr", 2.0e7)
    max_spread = _f(params, "max_spread_bps", 200.0)
    w_mom = _f(params, "w_mom", 0.30)
    mom_leg = _i(params, "mom_leg", 120, minimum=40)
    w_ir = _f(params, "w_ir", 0.15)
    ir_leg = _i(params, "ir_leg", 126, minimum=40)
    w_lv = _f(params, "w_lowvol", 0.55)
    ma_leg = _i(params, "ma_leg", 100, minimum=40)
    below_mult = _f(params, "below_ma_mult", 0.65)
    breadth_hi = _f(params, "breadth_hi", 0.35)
    breadth_w = _f(params, "breadth_tilt", 0.35)
    target_vol = _f(params, "target_vol", 0.18)
    gross_min = _f(params, "gross_min", 0.55)
    cov_window = _i(params, "cov_window", 90, minimum=40)
    vol_floor = _f(params, "vol_floor", 0.006)
    throttle_scale = _f(params, "throttle_scale", 0.55)
    throttle_floor = _f(params, "throttle_floor", 0.72)
    mkt_vol_win = _i(params, "mkt_vol_window", 20, minimum=10)
    mkt_norm_win = _i(params, "mkt_norm_window", 252, minimum=60)
    final_floor = _f(params, "final_gross_floor", 0.50)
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

    # Equal-weight liquid-universe market return, used only for the relative
    # volatility regime ratio (causal: cross-sectional mean of same-day returns).
    mkt_ret = np.nanmean(rets, axis=1)
    mkt_ret = np.where(np.isfinite(mkt_ret), mkt_ret, 0.0)
    mkt_vol = np.full(t_count, np.nan)
    for t in range(mkt_vol_win, t_count):
        mkt_vol[t] = float(np.std(mkt_ret[t - mkt_vol_win + 1 : t + 1], ddof=1)) * np.sqrt(_ANN)
    vol_ratio = np.ones(t_count)
    for t in range(mkt_norm_win, t_count):
        base = mkt_vol[max(0, t - mkt_norm_win) : t]
        base = base[np.isfinite(base)]
        if base.size >= 30:
            med = float(np.median(base))
            if med > 1e-8 and np.isfinite(mkt_vol[t]):
                vol_ratio[t] = float(np.clip(mkt_vol[t] / med, 0.2, 6.0))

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

    def trailing_mom(window):
        out = np.full_like(close, np.nan)
        for t in range(window, t_count):
            out[t] = close[t] / close[t - window] - 1.0
        return out

    mom = trailing_mom(mom_leg)

    ir = np.full_like(close, np.nan)
    for t in range(ir_leg + 5, t_count):
        hi = t - 5
        block = rets[hi - ir_leg + 1 : hi + 1, :]
        mu = np.nanmean(block, axis=0)
        sd = np.nanstd(block, axis=0)
        with np.errstate(invalid="ignore", divide="ignore"):
            ir[t] = np.where(sd > 1e-6, mu / sd, np.nan)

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

        vol_rank = _rank01(vol20[ridx][cand])
        calm = cand[vol_rank <= vol_q]
        if calm.size < hold_n:
            calm = cand[np.argsort(vol_rank, kind="stable")[:hold_n]]
        if calm.size < 5:
            continue

        mom_v = np.where(np.isfinite(mom[ridx][calm]), mom[ridx][calm], -9.9)
        ir_v = np.where(np.isfinite(ir[ridx][calm]), ir[ridx][calm], -9.9)
        lv_v = _rank01(-vol20[ridx][calm])

        above = np.isfinite(sma[ridx][cand]) & (close[ridx][cand] > sma[ridx][cand])
        breadth = float(np.mean(above)) if above.size else 0.0

        score = w_lv * lv_v + w_mom * _rank01(mom_v) + w_ir * _rank01(ir_v)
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
        ma_row = sma[ridx][sel]
        above_sel = np.isfinite(ma_row) & (close[ridx][sel] > ma_row)
        w = w * np.where(above_sel, 1.0, below_mult)
        w = w / w.sum()
        w = np.minimum(w, max(w_cap, 1.0 / float(sel.size)))
        w = w / w.sum()

        lo = max(0, ridx - cov_window + 1)
        block = close[lo + 1 : ridx + 1, :][:, sel] / close[lo:ridx, :][:, sel] - 1.0
        block = np.where(np.isfinite(block), block, 0.0)
        if block.shape[0] >= 30 and block.shape[1] >= 2:
            cov = np.atleast_2d(np.cov(block, rowvar=False, ddof=1))
            port_vol = float(np.sqrt(max(float(w @ cov @ w), 1e-12) * _ANN))
            gross = float(np.clip(target_vol / max(port_vol, 1e-6), gross_min, 1.0))
        else:
            gross = 1.0
        throttle = float(np.clip(1.55 - throttle_scale * vol_ratio[ridx], throttle_floor, 1.0))
        gross = float(np.clip(gross * throttle, final_floor, 1.0))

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
