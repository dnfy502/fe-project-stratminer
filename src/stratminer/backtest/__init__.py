"""Two-tier backtest engines, cost model and shared contracts."""

from __future__ import annotations

from .contract import (
    SignalFn,
    apply_rebalance_deadband,
    build_target_weights,
    compute_metrics,
    rebalance_signal_indices,
    validate_signals_df,
)
from .costs import OrderCostBreakdown, compute_order_cost, effective_one_way_rate
from .event_engine import run_event_backtest
from .vectorized import (
    PanelMatrices,
    build_signal_matrix,
    prepare_panel_matrices,
    run_vectorized_backtest,
)

__all__ = [
    "SignalFn",
    "validate_signals_df",
    "rebalance_signal_indices",
    "build_target_weights",
    "apply_rebalance_deadband",
    "compute_metrics",
    "OrderCostBreakdown",
    "compute_order_cost",
    "effective_one_way_rate",
    "PanelMatrices",
    "prepare_panel_matrices",
    "build_signal_matrix",
    "run_vectorized_backtest",
    "run_event_backtest",
]
