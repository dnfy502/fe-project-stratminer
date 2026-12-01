"""Append-only trial registry, holdout governance and agent feedback."""

from __future__ import annotations

from .feedback import (
    FEEDBACK_CATEGORIES,
    FEEDBACK_SEVERITIES,
    FEEDBACK_STATUSES,
    append_feedback,
    load_feedback,
)
from .store import HoldoutAccessError, RegistryFrozenError, TrialRegistry

__all__ = [
    "TrialRegistry",
    "RegistryFrozenError",
    "HoldoutAccessError",
    "append_feedback",
    "load_feedback",
    "FEEDBACK_CATEGORIES",
    "FEEDBACK_SEVERITIES",
    "FEEDBACK_STATUSES",
]
