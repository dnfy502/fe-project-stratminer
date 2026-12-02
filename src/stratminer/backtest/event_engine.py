"""Tier 2: slow, exact event-driven backtest engine.

This is the number that goes in the report. It replays the panel bar by bar
with integer shares, rupee cash, T+1 settlement, circuit-lock deferral and a
per-order cost breakdown taken from the statutory schedule. Tier 1 exists to
*filter* candidates; Tier 2 exists to be *right*.

Everything here is deterministic: no randomness, no reliance on dict iteration
order for fills (buy candidates are ranked by score, ties broken by column
index), and every fill price comes from the same adjusted panel the vectorised
engine consumes.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date

import numpy as np
import polars as pl

from ..types import (
    BacktestResult,
    CostProfileName,
    CostsConfig,
    FillMode,
    StrategySpec,
    TradeRecord,
)
from .contract import (
    apply_rebalance_deadband,
    build_target_weights,
    compute_metrics,
    rebalance_signal_indices,
)
from .costs import compute_order_cost, effective_one_way_rate
from .vectorized import (
    _FILL_SHIFT,
    PanelMatrices,
    build_signal_matrix,
    prepare_panel_matrices,
)

__all__ = ["run_event_backtest"]

#: Advisory threshold above which a name is treated as large-cap for spread floors.
_LARGE_CAP_ADV_INR = 5.0e7


@dataclass(slots=True)
class _Holding:
    """One open long position, weighted-average cost basis."""

    shares: int
    basis: float  # rupee cost basis of the current shares (excludes fees)
    entry_cost: float  # buy-side fees allocated to the current shares
    entry_date: date
    entry_index: int


class _EventSimulator:
    def __init__(
        self,
        matrices: PanelMatrices,
        scores: np.ndarray,
        strategy: StrategySpec,
        costs_config: CostsConfig,
        cost_profile: CostProfileName,
        fill_mode: FillMode,
        initial_capital_inr: float,
        t1_settlement: bool,
        max_buy_defer_days: int,
        eval_start_index: int = 0,
    ) -> None:
        self.m = matrices
        self.scores = scores
        self.strategy = strategy
        self.profile = costs_config.get_profile(cost_profile)
        self.schedule = costs_config.get_schedule(cost_profile)
        self.fill_mode = fill_mode
        self.open_mode = fill_mode != "next_close"
        self.shift = _FILL_SHIFT[fill_mode]
        self.t1 = t1_settlement
        self.max_buy_defer_days = max(int(max_buy_defer_days), 0)

        self.n_dates = matrices.num_dates
        self.n_isins = matrices.num_isins
        self.dates = matrices.date_list

        self.settled_cash = float(initial_capital_inr)
        self.unsettled_cash = 0.0
        self.holdings: dict[int, _Holding] = {}
        self.trades: list[TradeRecord] = []
        self.pending_sells: set[int] = set()
        self.pending_buys: dict[int, tuple[float, int, float]] = {}
        self.sold_today: set[int] = set()

        self.returns = np.zeros(self.n_dates)
        self.traded_notional = 0.0
        self.exposure_total = 0.0
        self.exposure_obs = 0
        self.names_total = 0.0
        self.equity_total = 0.0
        self.equity_prev = float(initial_capital_inr)
        self.start_index = max(int(eval_start_index), 0)

        avg_ticket = max(initial_capital_inr / float(max(strategy.top_n, 1)), 1.0)
        self.buy_rate_estimate = effective_one_way_rate(
            "buy", self.profile, self.schedule, avg_ticket_inr=avg_ticket
        )

        self._rebalance_days = set(
            rebalance_signal_indices(self.dates, strategy.rebalance_freq)
        )
        self.num_rebalances = 0

    # -- valuation ---------------------------------------------------------
    def _equity(self, price: np.ndarray) -> float:
        value = self.settled_cash + self.unsettled_cash
        for idx, holding in self.holdings.items():
            value += holding.shares * float(price[idx])
        return value

    def _weights(self, price: np.ndarray, equity: float) -> np.ndarray:
        weights = np.zeros(self.n_isins, dtype=np.float64)
        if equity <= 0.0:
            return weights
        for idx, holding in self.holdings.items():
            weights[idx] = holding.shares * float(price[idx]) / equity
        return weights

    def _holding_days(self, signal_idx: int) -> np.ndarray:
        days = np.zeros(self.n_isins, dtype=np.float64)
        for idx, holding in self.holdings.items():
            days[idx] = float(signal_idx - holding.entry_index)
        return days

    # -- costs -------------------------------------------------------------
    def _breakdown(self, idx: int, side: str, notional: float, day: int):
        breakdown = compute_order_cost(
            notional,
            "buy" if side == "buy" else "sell",
            self.profile,
            self.schedule,
            is_new_sell_scrip_today=idx not in self.sold_today,
            spread_proxy_bps=float(self.m.spread_proxy_bps[day, idx]),
            vol_20d=float(self.m.vol_20d[day, idx]),
            adv_20d_inr=float(self.m.adv_20d_inr[day, idx]),
            is_large_cap=float(self.m.adv_20d_inr[day, idx]) >= _LARGE_CAP_ADV_INR,
        )
        if side == "sell":
            self.sold_today.add(idx)
        return breakdown

    # -- fills -------------------------------------------------------------
    def _blocked_buy(self, day: int, idx: int, price: float) -> bool:
        if price <= 0.0:
            return True
        if bool(self.m.limit_lock_mask[day, idx]):
            return True
        return not bool(self.m.tradable_mask[day, idx])

    def _blocked_sell(self, day: int, idx: int, price: float) -> bool:
        if price <= 0.0:
            return True
        # A lower/upper circuit means the print is not executable either way.
        return bool(self.m.limit_lock_mask[day, idx])

    def _buy(self, day: int, idx: int, shares: int, price: float) -> int:
        """Execute a buy, returning the number of shares actually filled.

        Fills are capped by the ADV participation limit and by *settled* cash
        only: under T+1 the proceeds of a same-day sale are not spendable.
        """

        if shares <= 0 or price <= 0.0:
            return 0

        adv = float(self.m.adv_20d_inr[day, idx])
        adv_cap_shares = int(
            (float(self.profile.max_adv_participation) * adv) // price
        )
        shares = min(shares, adv_cap_shares)
        shares = self._affordable_shares(shares, price, day, idx)
        if shares <= 0:
            return 0

        notional = shares * price
        breakdown = self._breakdown(idx, "buy", notional, day)
        total = notional + breakdown.total_cost
        if total > self.settled_cash + 1e-9:
            return 0

        self.settled_cash -= total
        self.traded_notional += notional

        holding = self.holdings.get(idx)
        if holding is None:
            self.holdings[idx] = _Holding(
                shares=int(shares),
                basis=notional,
                entry_cost=breakdown.total_cost,
                entry_date=self.dates[day],
                entry_index=day,
            )
        else:
            holding.shares += int(shares)
            holding.basis += notional
            holding.entry_cost += breakdown.total_cost
        return int(shares)

    def _affordable_shares(self, shares: int, price: float, day: int, idx: int) -> int:
        target = int(shares)
        while target > 0:
            notional = target * price
            breakdown = compute_order_cost(
                notional,
                "buy",
                self.profile,
                self.schedule,
                is_new_sell_scrip_today=True,
                spread_proxy_bps=float(self.m.spread_proxy_bps[day, idx]),
                vol_20d=float(self.m.vol_20d[day, idx]),
                adv_20d_inr=float(self.m.adv_20d_inr[day, idx]),
                is_large_cap=float(self.m.adv_20d_inr[day, idx]) >= _LARGE_CAP_ADV_INR,
            )
            need = notional + breakdown.total_cost
            if need <= self.settled_cash + 1e-9:
                return target
            if target == 1:
                return 0
            scaled = int(target * self.settled_cash / need) if need > 0.0 else 0
            target = min(target - 1, max(scaled, 0))
        return 0

    def _sell(self, day: int, idx: int, shares: int, price: float) -> None:
        holding = self.holdings.get(idx)
        if holding is None or shares <= 0 or price <= 0.0:
            return
        shares = min(int(shares), holding.shares)
        if shares <= 0:
            return

        notional = shares * price
        breakdown = self._breakdown(idx, "sell", notional, day)
        proceeds = notional - breakdown.total_cost
        if self.t1:
            self.unsettled_cash += proceeds
        else:
            self.settled_cash += proceeds
        self.traded_notional += notional

        old_shares = holding.shares
        share_fraction = shares / float(old_shares)
        basis_allocated = holding.basis * share_fraction
        entry_cost_allocated = holding.entry_cost * share_fraction

        holding.shares = old_shares - shares
        holding.basis -= basis_allocated
        holding.entry_cost -= entry_cost_allocated

        total_cost = entry_cost_allocated + breakdown.total_cost
        gross_pnl = notional - basis_allocated
        net_pnl = gross_pnl - total_cost
        invested = basis_allocated + entry_cost_allocated

        self.trades.append(
            TradeRecord(
                isin=self.m.isins[idx],
                symbol=self.m.symbols[idx],
                entry_date=holding.entry_date,
                exit_date=self.dates[day],
                shares=int(shares),
                entry_price=basis_allocated / shares,
                exit_price=float(price),
                gross_pnl=float(gross_pnl),
                total_cost=float(total_cost),
                net_pnl=float(net_pnl),
                return_pct=float(net_pnl / invested) if invested > 0.0 else 0.0,
                holding_days=(self.dates[day] - holding.entry_date).days,
            )
        )

        if holding.shares == 0:
            del self.holdings[idx]

    # -- rebalance ---------------------------------------------------------
    def _rebalance(
        self,
        day: int,
        signal_idx: int,
        target: np.ndarray,
        price: np.ndarray,
        equity: float,
    ) -> None:
        target_shares = np.zeros(self.n_isins, dtype=np.int64)
        for idx in range(self.n_isins):
            weight = float(target[idx])
            if weight > 0.0 and price[idx] > 0.0:
                target_shares[idx] = int((weight * equity) // price[idx])

        # A fresh signal supersedes any outstanding buy intent.
        self.pending_buys.clear()

        for idx in sorted(self.holdings):
            held = self.holdings[idx].shares
            want = int(target_shares[idx])
            if want >= held:
                if target[idx] > 0.0:
                    self.pending_sells.discard(idx)
                continue
            if self._blocked_sell(day, idx, float(price[idx])):
                self.pending_sells.add(idx)
                continue
            self._sell(day, idx, held - want, float(price[idx]))
            if idx not in self.holdings:
                self.pending_sells.discard(idx)

        # Buy candidates: highest score first, ties on column index.
        score_row = self.scores[signal_idx]
        candidates = [
            idx
            for idx in range(self.n_isins)
            if target_shares[idx] > (self.holdings[idx].shares if idx in self.holdings else 0)
        ]
        candidates.sort(
            key=lambda idx: (
                -float(score_row[idx]) if np.isfinite(score_row[idx]) else np.inf,
                idx,
            )
        )

        for idx in candidates:
            held = self.holdings[idx].shares if idx in self.holdings else 0
            want = int(target_shares[idx])
            if want <= held:
                continue
            if self._blocked_buy(day, idx, float(price[idx])):
                self.pending_buys[idx] = (
                    float(target[idx]),
                    self.max_buy_defer_days,
                    float(score_row[idx]) if np.isfinite(score_row[idx]) else 0.0,
                )
                continue
            filled = self._buy(day, idx, want - held, float(price[idx]))
            if filled < want - held:
                # Partially funded (T+1 proceeds still settling) or ADV-capped:
                # keep the residual target for a retry on the next trading day.
                self.pending_buys[idx] = (
                    float(target[idx]),
                    self.max_buy_defer_days,
                    float(score_row[idx]) if np.isfinite(score_row[idx]) else 0.0,
                )

    def _execute_pending(self, day: int, price: np.ndarray) -> None:
        for idx in sorted(self.pending_sells):
            holding = self.holdings.get(idx)
            if holding is None:
                self.pending_sells.discard(idx)
                continue
            if self._blocked_sell(day, idx, float(price[idx])):
                continue
            self._sell(day, idx, holding.shares, float(price[idx]))
            self.pending_sells.discard(idx)

        if not self.pending_buys:
            return

        for idx in sorted(
            self.pending_buys, key=lambda key: (-self.pending_buys[key][2], key)
        ):
            weight, remaining, score = self.pending_buys[idx]
            if self._blocked_buy(day, idx, float(price[idx])):
                remaining -= 1
                if remaining <= 0:
                    del self.pending_buys[idx]
                else:
                    self.pending_buys[idx] = (weight, remaining, score)
                continue

            equity = self._equity(price)
            target_shares = int((weight * equity) // float(price[idx])) if price[idx] > 0 else 0
            held = self.holdings[idx].shares if idx in self.holdings else 0
            filled = 0
            if target_shares > held:
                filled = self._buy(day, idx, target_shares - held, float(price[idx]))
            if target_shares > held and filled < target_shares - held:
                remaining -= 1
                if remaining <= 0:
                    del self.pending_buys[idx]
                else:
                    self.pending_buys[idx] = (weight, remaining, score)
            else:
                del self.pending_buys[idx]

    # -- main loop ---------------------------------------------------------
    def run(self) -> tuple[np.ndarray, float, float]:
        first_day = self.start_index
        for day in range(first_day, self.n_dates):
            if self.t1:
                self.settled_cash += self.unsettled_cash
                self.unsettled_cash = 0.0

            self.sold_today = set()

            if day == first_day:
                self.equity_prev = float(self.settled_cash + self.unsettled_cash)
                self.returns[day] = 0.0
                self.equity_total += self.equity_prev
                if self.start_index > 0:
                    self.exposure_obs += 1
                continue

            price = (
                self.m.adj_open[day].astype(np.float64, copy=False)
                if self.open_mode
                else self.m.adj_close[day].astype(np.float64, copy=False)
            )

            equity_before = self._equity(price)
            signal_idx = day - self.shift
            if signal_idx >= 0 and signal_idx in self._rebalance_days:
                current_weights = self._weights(price, equity_before)
                target = build_target_weights(
                    self.scores[signal_idx],
                    self.m.vol_20d[signal_idx],
                    self.m.tradable_mask[signal_idx],
                    current_weights,
                    self._holding_days(signal_idx),
                    top_n=self.strategy.top_n,
                    weighting=self.strategy.weighting,
                    max_weight=self.strategy.max_weight,
                    min_holding_days=self.strategy.min_holding_days,
                    blocked=self.m.limit_lock_mask[signal_idx],
                )
                target = apply_rebalance_deadband(
                    target, current_weights, self.strategy.rebalance_deadband
                )
                self._rebalance(day, signal_idx, target, price, equity_before)
                self.num_rebalances += 1
            else:
                self._execute_pending(day, price)

            close_price = self.m.adj_close[day].astype(np.float64, copy=False)
            equity_close = self._equity(close_price)

            if self.equity_prev > 0.0:
                self.returns[day] = equity_close / self.equity_prev - 1.0
            else:
                self.returns[day] = 0.0

            invested = 0.0
            names_held = 0.0
            for idx, holding in self.holdings.items():
                value = holding.shares * float(close_price[idx])
                invested += value
                if equity_close > 0.0 and value / equity_close > 1e-6:
                    names_held += 1.0
            if equity_close > 0.0:
                self.exposure_total += min(invested / equity_close, 1.0)
            self.exposure_obs += 1
            self.names_total += names_held

            self.equity_total += equity_close
            self.equity_prev = equity_close

        return self.returns, self.traded_notional, self.exposure_total

    def liquidate_for_ledger(self) -> None:
        """Book mark-to-market closes for every open position.

        These records complete the trade ledger; they do **not** touch the
        return series and charge no exit cost (the portfolio is marked, not
        liquidated).
        """

        if self.n_dates == 0:
            return
        last_day = self.n_dates - 1
        close_price = self.m.adj_close[last_day]
        for idx in sorted(list(self.holdings)):
            holding = self.holdings[idx]
            price = float(close_price[idx])
            if holding.shares <= 0 or price <= 0.0:
                del self.holdings[idx]
                continue
            notional = holding.shares * price
            gross_pnl = notional - holding.basis
            net_pnl = gross_pnl - holding.entry_cost
            invested = holding.basis + holding.entry_cost
            self.trades.append(
                TradeRecord(
                    isin=self.m.isins[idx],
                    symbol=self.m.symbols[idx],
                    entry_date=holding.entry_date,
                    exit_date=self.dates[last_day],
                    shares=int(holding.shares),
                    entry_price=holding.basis / holding.shares,
                    exit_price=price,
                    gross_pnl=float(gross_pnl),
                    total_cost=float(holding.entry_cost),
                    net_pnl=float(net_pnl),
                    return_pct=float(net_pnl / invested) if invested > 0.0 else 0.0,
                    holding_days=(self.dates[last_day] - holding.entry_date).days,
                )
            )
            del self.holdings[idx]


def run_event_backtest(
    panel: pl.DataFrame,
    signals: pl.DataFrame,
    strategy: StrategySpec,
    costs_config: CostsConfig,
    *,
    cost_profile: CostProfileName = "base",
    fill_mode: FillMode = "next_open",
    initial_capital_inr: float = 1_000_000.0,
    t1_settlement: bool = True,
    max_buy_defer_days: int = 3,
    trial_id: str | None = None,
    benchmark_returns: np.ndarray | None = None,
    eval_start_date: date | None = None,
) -> BacktestResult:
    """Run the exact Tier 2 event-driven backtest.

    ``eval_start_date`` starts the ledger in cash on that date while signals may
    still use the full warmup panel. With ``None`` (or a first-date start) the
    engine behaves exactly as before.
    """

    if initial_capital_inr <= 0.0:
        raise ValueError("initial_capital_inr must be positive")
    if fill_mode not in _FILL_SHIFT:
        raise ValueError(f"unsupported fill_mode: {fill_mode!r}")

    matrices = prepare_panel_matrices(panel)
    if matrices.num_dates == 0 or matrices.num_isins == 0:
        raise ValueError("panel has no usable rows")

    eval_idx = 0
    if eval_start_date is not None:
        eval_idx = matrices.num_dates
        for index, when in enumerate(matrices.date_list):
            if when >= eval_start_date:
                eval_idx = index
                break
        if eval_idx >= matrices.num_dates:
            raise ValueError(
                f"eval_start_date {eval_start_date} is after the last panel date"
            )

    scores = build_signal_matrix(signals, matrices.date_list, matrices.isins)

    simulator = _EventSimulator(
        matrices=matrices,
        scores=scores,
        strategy=strategy,
        costs_config=costs_config,
        cost_profile=cost_profile,
        fill_mode=fill_mode,
        initial_capital_inr=initial_capital_inr,
        t1_settlement=t1_settlement,
        max_buy_defer_days=max_buy_defer_days,
        eval_start_index=eval_idx,
    )
    returns_full, traded_notional, exposure_total = simulator.run()
    simulator.liquidate_for_ledger()

    dates = matrices.date_list[eval_idx:] if eval_idx > 0 else matrices.date_list
    returns = returns_full[eval_idx:] if eval_idx > 0 else returns_full
    n_eval_dates = len(dates)
    years = n_eval_dates / 252.0
    equity_obs = simulator.exposure_obs
    if eval_idx > 0:
        avg_equity = (
            simulator.equity_total / float(equity_obs)
            if equity_obs > 0
            else initial_capital_inr
        )
    else:
        avg_equity = (
            simulator.equity_total / float(matrices.num_dates)
            if matrices.num_dates > 0
            else initial_capital_inr
        )
    one_way_notional = 0.5 * traded_notional
    annual_turnover = (
        one_way_notional / avg_equity / years if years > 0.0 and avg_equity > 0.0 else 0.0
    )
    exposure = min(max(exposure_total / float(max(equity_obs, 1)), 0.0), 1.0)
    avg_names_held = (
        float(simulator.names_total / float(equity_obs)) if equity_obs > 0 else 0.0
    )

    aligned_benchmark = benchmark_returns
    if eval_idx > 0 and benchmark_returns is not None:
        candidate_bench = np.asarray(benchmark_returns, dtype=np.float64).reshape(-1)
        if candidate_bench.size == matrices.num_dates:
            aligned_benchmark = candidate_bench[eval_idx:]

    metrics = compute_metrics(
        dates,
        returns.tolist(),
        trades=simulator.trades,
        annual_turnover=annual_turnover,
        exposure=exposure,
        benchmark_returns=aligned_benchmark,
    )

    metadata: dict[str, object] = {
        "engine": "tier2_event",
        "num_rebalances": simulator.num_rebalances,
        "num_dates": int(n_eval_dates),
        "num_isins": matrices.num_isins,
        "initial_capital_inr": float(initial_capital_inr),
        "t1_settlement": bool(t1_settlement),
        "max_buy_defer_days": int(max_buy_defer_days),
        "traded_notional_inr": float(traded_notional),
        "rebalance_freq": strategy.rebalance_freq,
        "top_n": strategy.top_n,
        "weighting": strategy.weighting,
        "rebalance_deadband": float(strategy.rebalance_deadband),
        "exposure": float(exposure),
        "avg_names_held": float(avg_names_held),
    }
    if eval_start_date is not None:
        metadata["eval_start_date"] = eval_start_date.isoformat()

    resolved_trial_id = (
        str(trial_id) if trial_id else f"t2-{strategy.name}-{uuid.uuid4().hex[:12]}"
    )

    return BacktestResult(
        trial_id=resolved_trial_id,
        strategy=strategy,
        tier="tier2_event",
        cost_profile=cost_profile,
        fill_mode=fill_mode,
        start_date=dates[0],
        end_date=dates[-1],
        metrics=metrics,
        daily_dates=list(dates),
        daily_returns=[float(value) for value in returns],
        trades=list(simulator.trades),
        metadata=metadata,
    )
