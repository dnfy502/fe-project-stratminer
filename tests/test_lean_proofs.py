"""Integration tests for the zero-dependency Lean 4 formalisation in ``lean/``.

These tests are deliberately toolchain-gated: the rest of the repository must
keep working on machines without Lean.  When ``lake`` is available they verify
the three properties the proofs claim:

* the project builds with **zero** errors and **zero** warnings;
* no source file hides a ``sorry``, ``admit`` or custom ``axiom``;
* every exported theorem depends only on Lean's standard axioms.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[1]
_LEAN_DIR = _REPO_ROOT / "lean"

# Theorems whose axiom footprint is audited by ``#print axioms``.
_AUDITED_THEOREMS = (
    "StratMinerProofs.rolling_indicator_causal",
    "StratMinerProofs.execution_shift_predictable",
    "StratMinerProofs.held_weight_previsible",
    "StratMinerProofs.direct_weights_budget_safe",
    "StratMinerProofs.indian_cost_monotonicity",
    "StratMinerProofs.indian_cost_monotonicity_mult",
    "StratMinerProofs.nseDelivery2026_valid",
)

# Lean's built-in axioms.  Anything else would indicate an extra assumption.
_STANDARD_AXIOMS = {"propext", "Quot.sound", "Classical.choice"}

_SORRY_RE = re.compile(r"\bsorry\b")
_ADMIT_RE = re.compile(r"\badmit\b")
_AXIOM_RE = re.compile(r"(?m)^\s*(?:private\s+)?axiom\s")
_AXIOM_DEPENDS_RE = re.compile(r"'([^']+)' depends on axioms: \[([^\]]*)\]")
_AXIOM_NONE_RE = re.compile(r"'([^']+)' does not depend on any axioms")


def _find_lake() -> Path | None:
    """Return ``lake`` from ``PATH``, else the elan toolchain shim, else ``None``."""
    on_path = shutil.which("lake")
    if on_path is not None:
        return Path(on_path)

    elan_lake = Path.home() / ".elan" / "bin" / "lake"
    if elan_lake.is_file() and os.access(elan_lake, os.X_OK):
        return elan_lake
    return None


def _lean_env(lake: Path) -> dict[str, str]:
    """Environment with the toolchain directory first so ``lean`` resolves."""
    env = os.environ.copy()
    env["PATH"] = str(lake.parent) + os.pathsep + env.get("PATH", "")
    return env


def _strip_lean_comments(source: str) -> str:
    """Remove ``--`` line comments and (nestable) ``/- ... -/`` block comments.

    Newlines inside block comments are preserved so that line-anchored checks
    still see the original layout.
    """
    out: list[str] = []
    index = 0
    depth = 0
    length = len(source)
    while index < length:
        pair = source[index : index + 2]
        if depth == 0 and pair == "--":
            while index < length and source[index] != "\n":
                index += 1
            continue
        if pair == "/-":
            depth += 1
            index += 2
            continue
        if depth > 0 and pair == "-/":
            depth -= 1
            index += 2
            continue
        if depth == 0:
            out.append(source[index])
        elif source[index] == "\n":
            out.append("\n")
        index += 1
    return "".join(out)


def _find_lake_or_skip() -> Path:
    lake = _find_lake()
    if lake is None:
        pytest.skip("lake toolchain not installed")
    return lake


def test_lean_project_builds_cleanly() -> None:
    """``lake build`` must succeed without compiler warnings or errors."""
    lake = _find_lake_or_skip()

    result = subprocess.run(
        [str(lake), "build"],
        cwd=_LEAN_DIR,
        env=_lean_env(lake),
        capture_output=True,
        text=True,
        timeout=600,
        check=False,
    )

    output = result.stdout + result.stderr
    assert result.returncode == 0, f"lake build failed:\n{output}"
    assert "warning:" not in output, f"compiler warning emitted:\n{output}"
    assert "error:" not in output, f"compiler error emitted:\n{output}"


def test_lean_sources_have_no_sorry_or_custom_axioms() -> None:
    """No source file may contain ``sorry``, ``admit`` or a custom ``axiom``."""
    sources = [
        path
        for path in _LEAN_DIR.rglob("*.lean")
        if ".lake" not in path.relative_to(_LEAN_DIR).parts
    ]
    assert sources, "no Lean sources found under lean/"

    for path in sources:
        code = _strip_lean_comments(path.read_text(encoding="utf-8"))
        rel = path.relative_to(_REPO_ROOT)
        assert not _SORRY_RE.search(code), f"{rel} contains 'sorry'"
        assert not _ADMIT_RE.search(code), f"{rel} contains 'admit'"
        assert not _AXIOM_RE.search(code), f"{rel} declares a custom axiom"


def test_lean_axioms_are_standard_only() -> None:
    """Every audited theorem must rest only on Lean's standard axioms."""
    lake = _find_lake_or_skip()

    script = "import StratMinerProofs\n"
    script += "".join(f"#print axioms {name}\n" for name in _AUDITED_THEOREMS)

    result = subprocess.run(
        [str(lake), "env", "lean", "--stdin"],
        cwd=_LEAN_DIR,
        env=_lean_env(lake),
        input=script,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )

    output = result.stdout + result.stderr
    assert result.returncode == 0, f"#print axioms failed:\n{output}"

    parsed: dict[str, set[str]] = {}
    for name, raw in _AXIOM_DEPENDS_RE.findall(output):
        parsed[name] = {item.strip() for item in raw.split(",") if item.strip()}
    for name in _AXIOM_NONE_RE.findall(output):
        parsed[name] = set()

    assert "sorryAx" not in output, f"sorryAx leaked into the proofs:\n{output}"

    for name in _AUDITED_THEOREMS:
        assert name in output, f"#print axioms produced no output for {name}"
        axioms = parsed.get(name, set())
        assert axioms <= _STANDARD_AXIOMS, (
            f"{name} depends on non-standard axioms: {sorted(axioms - _STANDARD_AXIOMS)}"
        )
