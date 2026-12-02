"""Wave 4: the mining orchestrator, scorecard reporting and public exports.

This package ties the fast Tier 1 sweep, the adversarial Tier 2 verification
suite, the append-only registry and the one-shot holdout into one honest
research lifecycle. Nothing here changes the statistical rules; it only makes
them run in the right order and refuse to run in the wrong one.
"""

from __future__ import annotations

from .reporting import (
    render_holdout_comparison_md,
    render_mining_summary_md,
    render_verification_report_md,
    save_report_bundle,
)
from .runner import (
    MiningSummary,
    compare_signals,
    evaluate_holdout,
    get_research_history,
    inspect_trial,
    make_custom_signal_fn,
    run_custom_candidate_file,
    run_mining_sweep,
    verify_top_candidates,
)

__all__ = [
    "MiningSummary",
    "compare_signals",
    "run_mining_sweep",
    "run_custom_candidate_file",
    "make_custom_signal_fn",
    "verify_top_candidates",
    "evaluate_holdout",
    "get_research_history",
    "inspect_trial",
    "render_mining_summary_md",
    "render_verification_report_md",
    "render_holdout_comparison_md",
    "save_report_bundle",
]
