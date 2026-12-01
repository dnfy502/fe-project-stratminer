"""Wave 3 strategy library: strictly causal signal families and candidate grids."""

from __future__ import annotations

from .library import (
    STRATEGY_REGISTRY,
    StrategyDefinition,
    generate_candidate_grid,
    get_param_neighbors,
    get_signal_fn,
    get_strategy_definition,
    list_families,
)

__all__ = [
    "STRATEGY_REGISTRY",
    "StrategyDefinition",
    "generate_candidate_grid",
    "get_param_neighbors",
    "get_signal_fn",
    "get_strategy_definition",
    "list_families",
]
