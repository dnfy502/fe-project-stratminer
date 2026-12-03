"""Parallel-safe upward feedback channel for research agents.

Mining and verification agents routinely discover things that the coordinator
and the human operator need to see: a gate that looks miscalibrated, a data
quality problem, a surprising cost finding, or a feature worth building. This
module gives them a tiny append-only JSONL ledger for those notes.

Writes take an exclusive ``fcntl.flock`` on ``registry/.agent_feedback.lock`` so
concurrent agents never interleave half-written lines. Readers are lock-free:
each line is an independent JSON object, so a truncated tail (if a process dies
mid-write) is simply skipped.
"""

from __future__ import annotations

import json
import os
import secrets
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

try:
    import fcntl
except ImportError:  # pragma: no cover - Windows fallback
    fcntl = None  # type: ignore[assignment]

__all__ = [
    "FEEDBACK_CATEGORIES",
    "FEEDBACK_FILENAME",
    "FEEDBACK_LOCK_FILENAME",
    "FEEDBACK_SEVERITIES",
    "FEEDBACK_STATUSES",
    "append_feedback",
    "feedback_path",
    "load_feedback",
]

FEEDBACK_FILENAME = "agent_feedback.jsonl"
FEEDBACK_LOCK_FILENAME = ".agent_feedback.lock"

FEEDBACK_CATEGORIES: tuple[str, ...] = (
    "bug",
    "gate_diagnosis",
    "feature_request",
    "data_issue",
    "cost_finding",
    "other",
)
FEEDBACK_SEVERITIES: tuple[str, ...] = ("low", "medium", "high", "blocker")
FEEDBACK_STATUSES: tuple[str, ...] = ("open", "acknowledged", "resolved")


def _registry_dir(project_root: str | Path) -> Path:
    return Path(project_root) / "registry"


def feedback_path(project_root: str | Path) -> Path:
    """Return the JSONL ledger path for ``project_root``."""
    return _registry_dir(project_root) / FEEDBACK_FILENAME


def _validate_choice(name: str, value: str, allowed: tuple[str, ...]) -> str:
    cleaned = str(value).strip().lower()
    if cleaned not in allowed:
        raise ValueError(f"invalid {name}: {value!r} (expected one of {', '.join(allowed)})")
    return cleaned


def append_feedback(
    project_root: str | Path,
    *,
    experiment_id: str,
    island: str,
    agent: str,
    category: str,
    severity: str,
    title: str,
    detail: str,
    trial_id: str | None = None,
    status: str = "open",
) -> dict[str, Any]:
    """Append one feedback record and return the stored dict.

    The write is serialised with an exclusive ``flock`` so several mining
    workers can log diagnoses at the same time without corrupting the ledger.
    """

    category = _validate_choice("category", category, FEEDBACK_CATEGORIES)
    severity = _validate_choice("severity", severity, FEEDBACK_SEVERITIES)
    status = _validate_choice("status", status, FEEDBACK_STATUSES)

    timestamp = datetime.now(UTC).isoformat()
    record: dict[str, Any] = {
        "feedback_id": f"fb-{secrets.token_hex(5)}",
        "timestamp": timestamp,
        "experiment_id": str(experiment_id),
        "island": str(island),
        "agent": str(agent),
        "category": category,
        "severity": severity,
        "title": str(title),
        "detail": str(detail),
        "trial_id": str(trial_id) if trial_id is not None else None,
        "status": status,
    }

    directory = _registry_dir(project_root)
    directory.mkdir(parents=True, exist_ok=True)
    lock_path = directory / FEEDBACK_LOCK_FILENAME
    data_path = directory / FEEDBACK_FILENAME
    line = json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n"

    with lock_path.open("a+", encoding="utf-8") as lock_handle:
        if fcntl is not None:
            fcntl.flock(lock_handle.fileno(), fcntl.LOCK_EX)
        try:
            with data_path.open("a", encoding="utf-8") as handle:
                handle.write(line)
                handle.flush()
                os.fsync(handle.fileno())
        finally:
            if fcntl is not None:
                fcntl.flock(lock_handle.fileno(), fcntl.LOCK_UN)

    return record


def load_feedback(
    project_root: str | Path,
    *,
    experiment_id: str | None = None,
    island: str | None = None,
    agent: str | None = None,
    category: str | None = None,
    severity: str | None = None,
    limit: int = 200,
) -> list[dict[str, Any]]:
    """Return stored feedback, newest first, skipping malformed lines."""

    path = feedback_path(project_root)
    if not path.is_file():
        return []

    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []

    records: list[dict[str, Any]] = []
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            payload = json.loads(line)
        except ValueError:
            continue
        if not isinstance(payload, dict):
            continue
        if experiment_id is not None and payload.get("experiment_id") != experiment_id:
            continue
        if island is not None and payload.get("island") != island:
            continue
        if agent is not None and payload.get("agent") != agent:
            continue
        if category is not None and payload.get("category") != category:
            continue
        if severity is not None and payload.get("severity") != severity:
            continue
        records.append(payload)

    records.sort(key=lambda item: str(item.get("timestamp") or ""), reverse=True)
    bounded = max(int(limit), 0)
    return records[:bounded]
