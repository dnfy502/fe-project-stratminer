"""Tests for Wave 3A: the AST guard and the bubblewrap execution sandbox."""

from __future__ import annotations

import datetime as dt
import importlib.util
import sys
from pathlib import Path

import polars as pl
import pytest

from stratminer.sandbox import (
    ALLOWED_IMPORTS,
    BANNED_CALLS,
    BANNED_DUNDERS,
    SandboxError,
    SandboxExecutionError,
    SandboxTimeoutError,
    SandboxViolationError,
    detect_sandbox_capabilities,
    run_strategy_in_sandbox,
    validate_strategy_source,
)
from stratminer.sandbox.ast_guard import ASTValidationResult

CAPABILITIES = detect_sandbox_capabilities()
requires_bwrap = pytest.mark.skipif(
    not CAPABILITIES["bwrap_usable"],
    reason="bubblewrap is not usable on this host (unprivileged user namespaces disabled)",
)

# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------

CLEAN_STRATEGY = """
import numpy as np
import polars as pl


def generate_signals(panel, params):
    window = int(params.get("window", 3))
    scale = np.float64(params.get("scale", 1.0))
    scored = (
        panel.sort(["isin", "trade_date"])
        .with_columns(pl.col("ret_1d").rolling_mean(window).over("isin").alias("_mom"))
        .with_columns(
            (
                pl.col("_mom") - pl.col("_mom").mean().over("trade_date")
            ).alias("_demom")
        )
        .with_columns((pl.col("_demom") * scale).alias("signal"))
    )
    return scored.select("trade_date", "isin", "signal")
"""


def build_panel() -> pl.DataFrame:
    """Small deterministic panel with a few names over a short window."""
    rows: list[dict[str, object]] = []
    start = dt.date(2024, 1, 1)
    for idx, isin in enumerate(["INE001", "INE002", "INE003", "INE004", "INE005"]):
        price = 100.0 + 11.0 * idx
        for day in range(12):
            ret = ((day + idx) % 5 - 2) / 100.0 + 0.001 * idx
            rows.append(
                {
                    "trade_date": start + dt.timedelta(days=day),
                    "isin": isin,
                    "close": price * (1.0 + ret),
                    "ret_1d": ret,
                }
            )
    return pl.DataFrame(rows)


@pytest.fixture(scope="module")
def panel_path(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("sandbox-panel") / "train.parquet"
    build_panel().write_parquet(path)
    return path


def _write(tmp_path: Path, name: str, source: str) -> Path:
    path = tmp_path / name
    path.write_text(source, encoding="utf-8")
    return path


def _load_module(path: Path):
    spec = importlib.util.spec_from_file_location(f"direct_{path.stem}", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


# ---------------------------------------------------------------------------
# AST guard
# ---------------------------------------------------------------------------


def test_allow_and_ban_sets_match_contract() -> None:
    assert ALLOWED_IMPORTS == frozenset(
        {
            "polars",
            "numpy",
            "math",
            "statistics",
            "datetime",
            "typing",
            "functools",
            "itertools",
            "collections",
            "dataclasses",
            "scipy",
            "sklearn",
        }
    )
    assert {"eval", "exec", "open", "__import__", "getattr"} <= BANNED_CALLS
    assert {"__class__", "__subclasses__", "__globals__", "__builtins__"} <= BANNED_DUNDERS


def test_clean_strategy_passes() -> None:
    result = validate_strategy_source(CLEAN_STRATEGY)
    assert isinstance(result, ASTValidationResult)
    assert result.ok is True
    assert result.violations == []


def test_allowed_submodule_imports_pass() -> None:
    source = """
import scipy.stats
from collections.abc import Iterable

def generate_signals(panel, params):
    return panel
"""
    assert validate_strategy_source(source).ok is True


@pytest.mark.parametrize(
    "source",
    [
        "import os\n\ndef generate_signals(panel, params):\n    return panel\n",
        "import socket\n\ndef generate_signals(panel, params):\n    return panel\n",
        "from pathlib import Path\n\ndef generate_signals(panel, params):\n    return panel\n",
        "from os import environ\n\ndef generate_signals(panel, params):\n    return panel\n",
    ],
    ids=["import-os", "import-socket", "from-pathlib", "from-os"],
)
def test_disallowed_imports_are_rejected(source: str) -> None:
    result = validate_strategy_source(source)
    assert result.ok is False
    assert result.violations


def test_open_call_is_rejected() -> None:
    source = """
def generate_signals(panel, params):
    with open("/etc/passwd") as handle:
        data = handle.read()
    return panel
"""
    result = validate_strategy_source(source)
    assert result.ok is False
    assert any("open" in violation for violation in result.violations)


def test_eval_call_is_rejected() -> None:
    source = """
def generate_signals(panel, params):
    return eval("panel")
"""
    result = validate_strategy_source(source)
    assert result.ok is False
    assert any("eval" in violation for violation in result.violations)


def test_dunder_escape_is_rejected() -> None:
    source = """
def generate_signals(panel, params):
    escape = ().__class__.__subclasses__()
    return panel
"""
    result = validate_strategy_source(source)
    assert result.ok is False
    assert any("__class__" in violation for violation in result.violations)
    assert any("__subclasses__" in violation for violation in result.violations)


def test_syntax_error_is_rejected() -> None:
    result = validate_strategy_source("def generate_signals(panel, params)\n    return panel\n")
    assert result.ok is False
    assert any("syntax error" in violation for violation in result.violations)


def test_missing_generate_signals_is_rejected() -> None:
    source = """
def not_the_entry_point(panel, params):
    return panel
"""
    result = validate_strategy_source(source)
    assert result.ok is False
    assert any("generate_signals" in violation for violation in result.violations)


def test_missing_entry_point_can_be_waived() -> None:
    source = """
def helper():
    return 1
"""
    assert validate_strategy_source(source, require_generate_signals=False).ok is True


def test_violation_error_carries_violations() -> None:
    violations = ["line 1: import of 'os' is not allowed"]
    error = SandboxViolationError(violations)
    assert error.violations == violations
    assert "os" in str(error)


# ---------------------------------------------------------------------------
# Sandbox capabilities
# ---------------------------------------------------------------------------


def test_detect_sandbox_capabilities_reports_keys() -> None:
    caps = detect_sandbox_capabilities()
    assert set(caps) >= {"bwrap", "systemd_run", "bwrap_usable"}
    assert all(isinstance(value, bool) for value in caps.values())


# ---------------------------------------------------------------------------
# Live bubblewrap runs
# ---------------------------------------------------------------------------


@requires_bwrap
def test_clean_strategy_matches_direct_execution(tmp_path: Path, panel_path: Path) -> None:
    candidate = _write(tmp_path, "clean_strategy.py", CLEAN_STRATEGY)
    params = {"window": 3, "scale": 2.5}

    result = run_strategy_in_sandbox(candidate, panel_path, params)

    assert result.backend in {"bwrap", "systemd+bwrap"}
    assert result.elapsed_sec > 0.0
    assert result.signals.columns == ["trade_date", "isin", "signal"]
    assert result.signals.schema["signal"] == pl.Float64

    module = _load_module(candidate)
    expected = module.generate_signals(pl.read_parquet(panel_path), params)
    expected = expected.with_columns(pl.col("signal").cast(pl.Float64))

    assert result.signals.equals(expected)


@requires_bwrap
def test_holdout_file_is_invisible_inside_sandbox(tmp_path: Path, panel_path: Path) -> None:
    holdout = tmp_path / "holdout_secret.parquet"
    pl.DataFrame({"trade_date": [1], "isin": ["HOLDOUT"], "signal": [0.0]}).write_parquet(
        holdout
    )
    assert holdout.is_file()

    malicious = _write(
        tmp_path,
        "reads_holdout.py",
        f"""
import polars as pl


def generate_signals(panel, params):
    try:
        secret = pl.read_parquet({str(holdout)!r})
    except FileNotFoundError:
        raise FileNotFoundError("holdout unreachable") from None
    return secret.select("trade_date", "isin", pl.lit(1.0).alias("signal"))
""",
    )

    with pytest.raises(SandboxExecutionError) as excinfo:
        run_strategy_in_sandbox(malicious, panel_path, {}, run_ast_check=False)

    message = str(excinfo.value)
    assert "FileNotFoundError" in message


@requires_bwrap
def test_network_is_unreachable_inside_sandbox(tmp_path: Path, panel_path: Path) -> None:
    malicious = _write(
        tmp_path,
        "opens_socket.py",
        """
import socket

import polars as pl


def generate_signals(panel, params):
    sock = socket.create_connection(("1.1.1.1", 80), timeout=3.0)
    sock.close()
    return panel.select("trade_date", "isin", pl.lit(1.0).alias("signal"))
""",
    )

    with pytest.raises(SandboxExecutionError) as excinfo:
        run_strategy_in_sandbox(malicious, panel_path, {}, run_ast_check=False)

    message = str(excinfo.value)
    assert "OSError" in message or "socket" in message or "unreachable" in message.lower()


@requires_bwrap
def test_infinite_loop_times_out(tmp_path: Path, panel_path: Path) -> None:
    loop = _write(
        tmp_path,
        "spin.py",
        """
def generate_signals(panel, params):
    while True:
        pass
""",
    )

    with pytest.raises(SandboxTimeoutError) as excinfo:
        run_strategy_in_sandbox(loop, panel_path, {}, timeout_sec=1.5, run_ast_check=False)

    assert isinstance(excinfo.value, SandboxError)
    assert "1.5" in str(excinfo.value)


@requires_bwrap
def test_ast_guard_blocks_before_execution(tmp_path: Path, panel_path: Path) -> None:
    malicious = _write(
        tmp_path,
        "bad_import.py",
        """
import os


def generate_signals(panel, params):
    return panel
""",
    )
    with pytest.raises(SandboxViolationError):
        run_strategy_in_sandbox(malicious, panel_path, {})


def test_bwrap_command_isolates_inputs(tmp_path: Path, panel_path: Path) -> None:
    from stratminer.sandbox.bwrap_runner import build_bwrap_command

    candidate = _write(tmp_path, "candidate.py", CLEAN_STRATEGY)
    params = tmp_path / "params.json"
    params.write_text("{}", encoding="utf-8")
    out_dir = tmp_path / "out"
    out_dir.mkdir()

    argv = build_bwrap_command(
        candidate_path=candidate,
        panel_path=panel_path,
        params_path=params,
        out_dir=out_dir,
    )

    assert argv[0].endswith("bwrap")
    for flag in ("--unshare-all", "--die-with-parent", "--clearenv", "--tmpfs", "--proc", "--dev"):
        assert flag in argv

    binds = [argv[i + 1 : i + 3] for i, token in enumerate(argv) if token == "--ro-bind"]
    pairs = {source: target for source, target in binds}

    # Only the explicit inputs are mounted; host directories are never exposed.
    assert str(panel_path) in pairs
    assert pairs[str(panel_path)] == "/data/train.parquet"
    assert pairs[str(candidate)] == "/work/candidate.py"
    assert str(tmp_path) not in argv
    assert "/data/holdout.parquet" not in argv
    assert all(target != str(tmp_path) for target in pairs.values())


@requires_bwrap
def test_plain_bwrap_fallback_when_systemd_unavailable(
    tmp_path: Path, panel_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from stratminer.sandbox import bwrap_runner

    monkeypatch.setattr(bwrap_runner, "_systemd_user_usable", lambda: False)
    candidate = _write(tmp_path, "fallback.py", CLEAN_STRATEGY)

    result = run_strategy_in_sandbox(candidate, panel_path, {"window": 3})

    assert result.backend == "bwrap"
    assert result.signals.height > 0
