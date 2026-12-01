"""Wave 7 tests: the parallel-safe upward agent feedback channel."""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from stratminer.cli import main
from stratminer.registry.feedback import (
    FEEDBACK_CATEGORIES,
    append_feedback,
    feedback_path,
    load_feedback,
)


def _append(project_root: Path, index: int, **overrides: object) -> dict:
    payload: dict[str, object] = {
        "experiment_id": "exp_feedback",
        "island": "portfolio_opt",
        "agent": "momentum_agent",
        "category": "gate_diagnosis",
        "severity": "high",
        "title": f"feedback {index}",
        "detail": f"detail {index}",
    }
    payload.update(overrides)
    return append_feedback(project_root, **payload)  # type: ignore[arg-type]


def test_append_and_load_roundtrip(tmp_path: Path) -> None:
    first = _append(tmp_path, 1)
    second = _append(tmp_path, 2, island="mean_reversion", agent="statarb_agent")

    assert first["feedback_id"].startswith("fb-")
    assert len(first["feedback_id"]) == 13
    assert first["category"] == "gate_diagnosis"
    assert first["severity"] == "high"
    assert first["status"] == "open"
    assert first["trial_id"] is None
    assert first["timestamp"]

    records = load_feedback(tmp_path)
    assert [record["feedback_id"] for record in records] == [
        second["feedback_id"],
        first["feedback_id"],
    ]

    portfolio = load_feedback(tmp_path, island="portfolio_opt")
    assert [record["feedback_id"] for record in portfolio] == [first["feedback_id"]]
    assert [
        record["feedback_id"] for record in load_feedback(tmp_path, agent="statarb_agent")
    ] == [second["feedback_id"]]
    assert load_feedback(tmp_path, category="bug") == []
    assert load_feedback(tmp_path, limit=1) == [second]


def test_append_validates_category_severity_and_status(tmp_path: Path) -> None:
    assert "bug" in FEEDBACK_CATEGORIES
    with pytest.raises(ValueError):
        _append(tmp_path, 1, category="not_a_category")
    with pytest.raises(ValueError):
        _append(tmp_path, 1, severity="catastrophic")
    with pytest.raises(ValueError):
        _append(tmp_path, 1, status="ignored")


def test_load_feedback_missing_and_malformed(tmp_path: Path) -> None:
    assert load_feedback(tmp_path) == []

    path = feedback_path(tmp_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    good = json.dumps(
        {
            "feedback_id": "fb-deadbeef00",
            "timestamp": "2026-01-01T00:00:00+00:00",
            "experiment_id": "exp",
            "island": "i",
            "agent": "a",
            "category": "bug",
            "severity": "low",
            "title": "ok",
            "detail": "fine",
            "trial_id": None,
            "status": "open",
        }
    )
    path.write_text("{this is not json}\n\n" + good + "\n", encoding="utf-8")

    records = load_feedback(tmp_path)
    assert len(records) == 1
    assert records[0]["feedback_id"] == "fb-deadbeef00"


def test_parallel_append_is_line_safe(tmp_path: Path) -> None:
    def worker(index: int) -> None:
        _append(
            tmp_path,
            index,
            island=f"island_{index % 3}",
            agent=f"agent_{index % 4}",
            category="feature_request" if index % 2 else "bug",
            severity="low",
        )

    with ThreadPoolExecutor(max_workers=12) as pool:
        list(pool.map(worker, range(80)))

    lines = feedback_path(tmp_path).read_text(encoding="utf-8").splitlines()
    assert len(lines) == 80
    parsed = [json.loads(line) for line in lines]
    assert all(isinstance(record, dict) for record in parsed)
    assert len({record["feedback_id"] for record in parsed}) == 80

    records = load_feedback(tmp_path, limit=200)
    assert len(records) == 80
    assert len({record["feedback_id"] for record in records}) == 80


def test_feedback_cli_write_then_list_json(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("stratminer.cli.get_project_root", lambda: tmp_path)

    code = main(
        [
            "feedback",
            "--island",
            "portfolio_opt",
            "--agent",
            "momentum_agent",
            "--category",
            "gate_diagnosis",
            "--severity",
            "blocker",
            "--title",
            "trim gate collapses diversified book",
            "--detail",
            "100-name book loses 80% of Sharpe after removing 5% of trades",
            "--trial-id",
            "trial-xyz",
            "--json",
        ]
    )
    assert code == 0
    record = json.loads(capsys.readouterr().out)
    assert record["severity"] == "blocker"
    assert record["trial_id"] == "trial-xyz"
    assert record["experiment_id"] == "default"

    code = main(["feedback", "--list", "--island", "portfolio_opt", "--json"])
    assert code == 0
    items = json.loads(capsys.readouterr().out)
    assert [item["feedback_id"] for item in items] == [record["feedback_id"]]

    code = main(["feedback", "--list", "--island", "other_island", "--json"])
    assert code == 0
    assert json.loads(capsys.readouterr().out) == []


def test_feedback_cli_write_requires_fields(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("stratminer.cli.get_project_root", lambda: tmp_path)
    code = main(["feedback", "--island", "portfolio_opt", "--title", "incomplete"])
    assert code == 2
    assert "missing required feedback fields" in capsys.readouterr().out


def test_feedback_cli_list_human_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("stratminer.cli.get_project_root", lambda: tmp_path)
    _append(tmp_path, 1, title="visible feedback title")

    code = main(["feedback", "--list"])
    assert code == 0
    output = capsys.readouterr().out
    assert "visible feedback title" in output
    assert "high" in output.lower()
