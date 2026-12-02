"""Statistical guardrails: DSR/PSR, ONC, CSCV PBO, purged CV and SPA.

This package is deliberately free of any dependency on the backtest engine, so
the statistical layer can be tested and reused in isolation.
"""

from __future__ import annotations

from .cv import CombinatorialPurgedKFold, PurgedKFold, WalkForwardSplitter
from .dsr import (
    DSRResult,
    ONCResult,
    annualized_sharpe,
    deflated_sharpe_ratio,
    expected_max_sharpe,
    minimum_backtest_length,
    non_annualized_sharpe,
    onc_effective_trials,
    probabilistic_sharpe_ratio,
)
from .multiple_testing import SPAResult, run_hansen_spa
from .pbo import PBOResult, cscv_pbo, deduplicate_trial_matrix

__all__ = [
    "DSRResult",
    "ONCResult",
    "PBOResult",
    "SPAResult",
    "annualized_sharpe",
    "non_annualized_sharpe",
    "probabilistic_sharpe_ratio",
    "expected_max_sharpe",
    "deflated_sharpe_ratio",
    "minimum_backtest_length",
    "onc_effective_trials",
    "cscv_pbo",
    "deduplicate_trial_matrix",
    "run_hansen_spa",
    "PurgedKFold",
    "CombinatorialPurgedKFold",
    "WalkForwardSplitter",
]
