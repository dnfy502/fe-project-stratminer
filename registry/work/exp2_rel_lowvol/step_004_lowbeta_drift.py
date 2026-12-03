"""Step 4 (island exp2_rel_lowvol): low-beta / low-vol drift book with profit harvesting.

Why this step
-------------
`rlv_hold30_v1` reached 8/10 gates (base Sharpe 1.14, exposure 93%, temporal
PASS, DSR 0.964) but the **top-5% trade trim collapsed the edge to 0.23**: the
P&L of a 30-name momentum-tilted book lives in a handful of tripled small/mid
caps.  The gate literally removes the best 5% of position episodes, so the fix
is to stop owning lottery tickets in the first place, not to add another
momentum twist.

Two changes, both from the island charter:

1. **Selection mode `lowbeta`** - trailing 120d beta against the equal-weighted
   liquid universe, lowest-beta quartile with a positive 120d drift, ranked by
   a low-beta / low-vol / mild-drift blend.  Low-beta compounders (FMCG, pharma,
   utilities, quality large caps) have far tighter per-trade return dispersion
   than momentum small caps, which is exactly what the trimmed-Sharpe gate
   rewards, and they fall less in the 2020 and 2022 bear phases.
   `mode=lowvol` keeps the pure relative low-vol variant for comparison.

2. **Profit harvesting** - when a held name is up `profit_cap` at a monthly
   rebalance it is sold and parked in a `cooldown_days` penalty box.  This
   truncates the right tail of per-trade returns (the trades the trim gate
   deletes) and recycles capital into still-cheap low-beta names.

Sizing keeps the charter promise: 20 names, inverse-vol weights capped at 7.5%,
gross = clip(target_vol / trailing-90d port vol, 0.70, 1.00), no absolute
volatility cutoff anywhere, so exposure stays high in every year.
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
    mode = str(params.get("mode", "lowbeta"))
    pool = _i(params, "pool", 250, minimum=20)
    hold_n = _i(params, "hold_n", 20, minimum=5)
    vol_q = _f(params, "vol_quantile", 0.60)
    beta_q = _f(params, "beta_quantile", 0.35)
    w_cap = _f(params, "weight_cap", 0.075)
    min_adv = _f(params, "min_adv_inr", 2.0e7)
    max_spread = _f(params, "max_spread_bps", 200.0)
    w_lv = _f(params, "w_lowvol", 0.35)
    w_beta = _f(params, "w_beta", 0.40)
    w_mom = _f(params, "w_mom", 0.25)
    mom_leg = _i(params, "mom_leg", 120, minimum=40)
    mom_ceiling = _f(params, "mom_ceiling", 9.0)
    mom_floor = _f(params, "mom_floor", -9.0)
    beta_leg = _i(params, "beta_leg", 120, minimum=40)
    ma_leg = _i(params, "ma_leg", 100, minimum=40)
    below_mult = _f(params, "below_ma_mult", 0.75)
    trend_mult_min = _f(params, "trend_mult_min", 0.0)
    target_vol = _f(params, "target_vol", 0.18)
    gross_min = _f(params, "gross_min", 0.70)
    cov_window = _i(params, "cov_window", 90, minimum=40)
    vol_floor = _f(params, "vol_floor", 0.006)
    profit_cap = _f(params, "profit_cap", 0.30)
    stop_loss = _f(params, "stop_loss", 0.0)
    cooldown = _i(params, "cooldown_days", 40, minimum=0)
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
    mkt_ret = np.nanmean(rets, axis=1)
    mkt_ret = np.where(np.isfinite(mkt_ret), mkt_ret, 0.0)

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
    mom = np.full_like(close, np.nan)
    for t in range(mom_leg, t_count):
        mom[t] = close[t] / close[t - mom_leg] - 1.0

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
    warmup = max(ma_leg, mom_leg, beta_leg) + 7
    comp = [idx for idx in comp if idx >= warmup]

    rows = []
    held = []
    entry_px = {}
    cooldown_until = {}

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

        # Trailing beta vs equal-weight universe, evaluated only at rebalances.
        lo = max(0, ridx - beta_leg + 1)
        block = rets[lo : ridx + 1, :]
        mkt = mkt_ret[lo : ridx + 1]
        dm = mkt - np.nanmean(mkt)
        var_m = float(np.sum(dm * dm))
        if var_m <= 1e-12:
            continue
        block_d = block - np.nanmean(block, axis=0)
        block_d = np.where(np.isfinite(block_d), block_d, 0.0)
        beta = (block_d * dm[:, None]).sum(axis=0) / var_m

        vol_rank = _rank01(vol20[ridx][cand])
        beta_v = np.where(np.isfinite(beta[cand]), beta[cand], 9.9)
        beta_rank = _rank01(beta_v)

        if mode == "lowbeta":
            keep = (beta_rank <= beta_q) & (vol_rank <= vol_q)
            universe = cand[keep]
            if universe.size < hold_n:
                # relax to the lowest-beta quartile only
                universe = cand[np.argsort(beta_rank, kind="stable")[: max(hold_n, int(cand.size * 0.5))]]
            if universe.size < 5:
                continue
        else:
            universe = cand[vol_rank <= vol_q]
            if universe.size < hold_n:
                universe = cand[np.argsort(vol_rank, kind="stable")[:hold_n]]
            if universe.size < 5:
                continue

        # Optional drift ceiling/floor: skip names whose trailing 120d move is
        # already extreme (the lottery tickets that dominate trimmed P&L).
        if mom_ceiling < 9.0 or mom_floor > -9.0:
            mm = mom[ridx][universe]
            mm_ok = ~np.isfinite(mm) | ((mm <= mom_ceiling) & (mm >= mom_floor))
            trimmed_universe = universe[mm_ok]
            if trimmed_universe.size >= max(6, int(hold_n * 0.5)):
                universe = trimmed_universe

        mom_v = np.where(np.isfinite(mom[ridx][universe]), mom[ridx][universe], -9.9)
        lv_v = _rank01(-vol20[ridx][universe])
        bt_v = _rank01(-np.where(np.isfinite(beta[universe]), beta[universe], 9.9))
        score = w_lv * lv_v + w_mom * _rank01(mom_v)
        if mode == "lowbeta":
            score = score + w_beta * bt_v
        # Prefer positive drift without demanding it (keeps exposure high).
        score = score + 0.05 * (mom_v > 0.0)
        ranked = universe[np.argsort(-score, kind="stable")]

        # Profit harvest / stop-loss on existing holdings at this rebalance.
        keep_held = []
        for pos in held:
            p = int(pos)
            px = close[ridx, p] if p < n_count else np.nan
            if not np.isfinite(px) or p not in set(int(x) for x in universe):
                entry_px.pop(p, None)
                continue
            ref = entry_px.get(p)
            gain = (px / ref - 1.0) if ref else 0.0
            if profit_cap > 0 and gain >= profit_cap:
                entry_px.pop(p, None)
                cooldown_until[p] = ridx + cooldown
                continue
            if stop_loss > 0 and gain <= -stop_loss:
                entry_px.pop(p, None)
                cooldown_until[p] = ridx + cooldown
                continue
            keep_held.append(p)

        target = list(keep_held[:hold_n])
        for pos in ranked:
            if len(target) >= hold_n:
                break
            p = int(pos)
            if p in target:
                continue
            if cooldown_until.get(p, -1) > ridx:
                continue
            target.append(p)
        held = target
        if len(target) < max(6, int(hold_n * 0.6)):
            continue

        sel = np.array(sorted(target), dtype=np.int64)
        for p in sel:
            if int(p) not in entry_px:
                pxi = close[ridx, int(p)]
                if np.isfinite(pxi) and pxi > 0:
                    entry_px[int(p)] = float(pxi)

        inv = 1.0 / np.maximum(vol20[ridx][sel], vol_floor)
        w = inv / inv.sum()
        ma_row = sma[ridx][sel]
        above_sel = np.isfinite(ma_row) & (close[ridx][sel] > ma_row)
        w = w * np.where(above_sel, 1.0, below_mult)
        w = w / w.sum()
        w = np.minimum(w, max(w_cap, 1.0 / float(sel.size)))
        w = w / w.sum()

        lo2 = max(0, ridx - cov_window + 1)
        blk = close[lo2 + 1 : ridx + 1, :][:, sel] / close[lo2:ridx, :][:, sel] - 1.0
        blk = np.where(np.isfinite(blk), blk, 0.0)
        if blk.shape[0] >= 30 and blk.shape[1] >= 2:
            cov = np.atleast_2d(np.cov(blk, rowvar=False, ddof=1))
            port_vol = float(np.sqrt(max(float(w @ cov @ w), 1e-12) * _ANN))
            gross = float(np.clip(target_vol / max(port_vol, 1e-6), gross_min, 1.0))
        else:
            gross = 1.0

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
