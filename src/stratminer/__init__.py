"""stratminer: Track 1 Indian equity strategy mining and verification platform."""

from __future__ import annotations

__version__ = "0.1.0"

from .types import (  # noqa: F401  (re-exported public contracts)
    EQUITY_PANEL_COLUMNS,
    BacktestResult,
    CostProfileConfig,
    CostSchedule,
    CostsConfig,
    ExperimentConfig,
    FillMode,
    GateCheckResult,
    PerformanceMetrics,
    StrategySpec,
    TradeRecord,
    VerificationReport,
)

__all__ = [
    "__version__",
    "EQUITY_PANEL_COLUMNS",
    "CostSchedule",
    "CostProfileConfig",
    "CostsConfig",
    "ExperimentConfig",
    "StrategySpec",
    "TradeRecord",
    "PerformanceMetrics",
    "BacktestResult",
    "GateCheckResult",
    "VerificationReport",
]
