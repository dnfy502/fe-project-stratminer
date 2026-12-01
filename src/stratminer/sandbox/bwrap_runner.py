"""Execute candidate strategies inside a Linux bubblewrap sandbox.

Threat model: mined strategies are machine-generated code and may be buggy,
resource-hungry or actively malicious. Two independent layers contain them:

1. :func:`stratminer.sandbox.ast_guard.validate_strategy_source` statically
   rejects unsafe source before it is ever run.
2. This module runs the candidate in a throw-away ``bwrap`` namespace that only
   sees the train panel (never the holdout file or the project tree), has no
   network, a read-only root, a private ``/tmp``, and a wall-clock timeout.

On hosts with a working ``systemd --user`` session the ``bwrap`` invocation is
additionally wrapped in a transient scope so cgroup limits (memory, CPU,
process count) are enforced. When that session is unavailable we fall back to
plain ``bwrap``, which still provides the filesystem/network isolation.
"""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import polars as pl

from stratminer.sandbox.ast_guard import SandboxViolationError, validate_strategy_source

WORKER_ENTRY_PATH: Path = Path(__file__).with_name("worker_entry.py")

# Read-only host directories needed by a dynamically linked CPython + Polars.
_SYSTEM_RO_PATHS: tuple[str, ...] = (
    "/usr",
    "/lib",
    "/lib64",
    "/bin",
    "/sbin",
    "/etc/alternatives",
    "/etc/ld.so.cache",
    "/etc/localtime",
)

SANDBOX_ENV: dict[str, str] = {
    "HOME": "/tmp",
    "TMPDIR": "/tmp",
    "PYTHONNOUSERSITE": "1",
    "PYTHONDONTWRITEBYTECODE": "1",
    "OPENBLAS_NUM_THREADS": "1",
    "OMP_NUM_THREADS": "1",
    "POLARS_MAX_THREADS": "2",
}

_STDERR_SNIPPET_CHARS = 4000


class SandboxError(RuntimeError):
    """Base class for sandbox infrastructure failures."""


class SandboxTimeoutError(SandboxError):
    """Raised when the sandboxed strategy exceeds its wall-clock budget."""


class SandboxExecutionError(SandboxError):
    """Raised when the sandboxed strategy exits non-zero or produces no output."""


@dataclass(frozen=True)
class SandboxRunResult:
    """Signals produced by a sandboxed strategy run."""

    signals: pl.DataFrame
    backend: str
    elapsed_sec: float
    stderr: str


# ---------------------------------------------------------------------------
# Capability probes (cached: probes cost a fork/exec each)
# ---------------------------------------------------------------------------


@lru_cache(maxsize=1)
def _bwrap_usable() -> bool:
    bwrap = shutil.which("bwrap")
    if bwrap is None:
        return False

    argv = [bwrap, "--unshare-all", "--die-with-parent", "--clearenv"]
    for path in ("/usr", "/lib", "/lib64", "/bin", "/sbin"):
        if Path(path).exists():
            argv += ["--ro-bind", path, path]
    argv += ["--proc", "/proc", "--dev", "/dev", "--setenv", "PATH", "/usr/bin:/bin"]
    argv.append("/usr/bin/true" if Path("/usr/bin/true").exists() else "true")

    try:
        completed = subprocess.run(
            argv,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=10.0,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return completed.returncode == 0


@lru_cache(maxsize=1)
def _systemd_user_usable() -> bool:
    systemd_run = shutil.which("systemd-run")
    if systemd_run is None:
        return False
    try:
        completed = subprocess.run(
            [systemd_run, "--user", "--scope", "--quiet", "--", "true"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=10.0,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return completed.returncode == 0


def detect_sandbox_capabilities() -> dict[str, bool]:
    """Report which isolation backends this host can actually provide."""
    return {
        "bwrap": shutil.which("bwrap") is not None,
        "systemd_run": shutil.which("systemd-run") is not None,
        "bwrap_usable": _bwrap_usable(),
        "systemd_user": _systemd_user_usable(),
    }


# ---------------------------------------------------------------------------
# Command construction
# ---------------------------------------------------------------------------


def _unique_existing_paths(paths: list[str]) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for raw in paths:
        path = Path(raw)
        if not path.exists():
            continue
        resolved = str(path)
        if resolved in seen:
            continue
        seen.add(resolved)
        ordered.append(resolved)
    return ordered


def _read_only_binds() -> list[tuple[str, str]]:
    """Host paths mounted read-only at their real locations inside the sandbox."""
    candidates = list(_SYSTEM_RO_PATHS)
    # Both the venv prefix and the base interpreter prefix are required: the
    # venv's python is a symlink into base_prefix and pyvenv.cfg lives in
    # sys.prefix, so exposing only one of them breaks the interpreter.
    candidates.append(sys.base_prefix)
    candidates.append(sys.prefix)

    binds: list[tuple[str, str]] = []
    for path in _unique_existing_paths(candidates):
        binds.append((path, path))
    return binds


def build_bwrap_command(
    *,
    candidate_path: Path,
    panel_path: Path,
    params_path: Path,
    out_dir: Path,
    panel_mount: str = "/data/train.parquet",
) -> list[str]:
    """Assemble the ``bwrap`` argv for one candidate run.

    Only the explicit files listed here are visible inside the namespace; the
    host ``/tmp``, the project tree and any holdout artifacts stay unmounted.
    """
    bwrap = shutil.which("bwrap")
    if bwrap is None:
        raise SandboxError("bubblewrap ('bwrap') is not installed on this host")

    argv: list[str] = [bwrap, "--unshare-all", "--die-with-parent", "--clearenv"]

    for source, target in _read_only_binds():
        argv += ["--ro-bind", source, target]

    # The only project-controlled inputs ever exposed to the candidate.
    argv += [
        "--ro-bind",
        str(WORKER_ENTRY_PATH),
        "/work/worker_entry.py",
        "--ro-bind",
        str(candidate_path),
        "/work/candidate.py",
        "--ro-bind",
        str(params_path),
        "/work/params.json",
        "--ro-bind",
        str(panel_path),
        panel_mount,
    ]

    argv += [
        "--tmpfs",
        "/tmp",
        "--proc",
        "/proc",
        "--dev",
        "/dev",
        "--bind",
        str(out_dir),
        "/out",
        "--chdir",
        "/work",
    ]

    env = dict(SANDBOX_ENV)
    env["PATH"] = os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin")
    for key, value in env.items():
        argv += ["--setenv", key, value]

    argv += [
        sys.executable,
        "/work/worker_entry.py",
        "--candidate",
        "/work/candidate.py",
        "--panel",
        panel_mount,
        "--params",
        "/work/params.json",
        "--out",
        "/out/signals.parquet",
    ]
    return argv


def _wrap_with_systemd_scope(
    argv: list[str],
    *,
    memory_max: str,
    cpu_quota: str,
    tasks_max: int,
) -> list[str]:
    systemd_run = shutil.which("systemd-run")
    if systemd_run is None:
        raise SandboxError("systemd-run is not installed on this host")
    return [
        systemd_run,
        "--user",
        "--scope",
        "--quiet",
        "-p",
        f"MemoryMax={memory_max}",
        "-p",
        f"CPUQuota={cpu_quota}",
        "-p",
        f"TasksMax={tasks_max}",
        "--",
        *argv,
    ]


def _kill_process_group(process: subprocess.Popen[str]) -> None:
    try:
        os.killpg(os.getpgid(process.pid), signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        process.kill()


def _run_subprocess(argv: list[str], timeout_sec: float) -> tuple[int, str]:
    """Run argv in its own session, hard-killing the whole group on timeout."""
    process = subprocess.Popen(
        argv,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    try:
        _, stderr = process.communicate(timeout=timeout_sec)
    except subprocess.TimeoutExpired:
        _kill_process_group(process)
        _, stderr = process.communicate()
        raise SandboxTimeoutError(
            f"strategy exceeded the {timeout_sec:g}s sandbox budget"
        ) from None

    return process.returncode if process.returncode is not None else -1, stderr or ""


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------


def run_strategy_in_sandbox(
    candidate_path: Path,
    train_parquet_path: Path,
    params: dict[str, Any],
    *,
    timeout_sec: float = 30.0,
    memory_max: str = "2G",
    cpu_quota: str = "100%",
    tasks_max: int = 32,
    use_systemd_scope: bool = True,
    run_ast_check: bool = True,
) -> SandboxRunResult:
    """Run ``candidate_path`` on the train panel inside bubblewrap.

    Args:
        candidate_path: Strategy module exposing ``generate_signals(panel, params)``.
        train_parquet_path: Train-only panel parquet mounted at ``/data/train.parquet``.
        params: JSON-serialisable parameters passed to the entry point.
        timeout_sec: Wall-clock budget; exceeded -> :class:`SandboxTimeoutError`.
        memory_max: cgroup ``MemoryMax`` (systemd scope only).
        cpu_quota: cgroup ``CPUQuota`` (systemd scope only).
        tasks_max: cgroup ``TasksMax`` (systemd scope only).
        use_systemd_scope: Wrap in a transient scope when the user session allows.
        run_ast_check: Statically validate the source first (recommended).

    Returns:
        A :class:`SandboxRunResult` with the signals frame and run metadata.

    Raises:
        SandboxViolationError: The source fails AST validation.
        SandboxTimeoutError: The run exceeds ``timeout_sec``.
        SandboxExecutionError: The sandbox process exits non-zero or emits no output.
        SandboxError: The sandbox infrastructure itself is unavailable.
    """
    candidate_path = Path(candidate_path)
    train_parquet_path = Path(train_parquet_path)
    if not candidate_path.is_file():
        raise SandboxError(f"candidate not found: {candidate_path}")
    if not train_parquet_path.is_file():
        raise SandboxError(f"train panel not found: {train_parquet_path}")
    if not WORKER_ENTRY_PATH.is_file():
        raise SandboxError(f"worker entry script missing: {WORKER_ENTRY_PATH}")

    if run_ast_check:
        source = candidate_path.read_text(encoding="utf-8")
        validation = validate_strategy_source(source)
        if not validation.ok:
            raise SandboxViolationError(validation.violations)

    if not _bwrap_usable():
        raise SandboxError(
            "bubblewrap is installed but not usable on this host "
            "(unprivileged user namespaces may be disabled)"
        )

    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="stratminer-sandbox-") as work:
        work_dir = Path(work)
        params_path = work_dir / "params.json"
        params_path.write_text(json.dumps(params, default=str), encoding="utf-8")
        out_dir = work_dir / "out"
        out_dir.mkdir()

        bwrap_argv = build_bwrap_command(
            candidate_path=candidate_path,
            panel_path=train_parquet_path,
            params_path=params_path,
            out_dir=out_dir,
        )

        backend = "bwrap"
        argv = bwrap_argv
        if use_systemd_scope and _systemd_user_usable():
            argv = _wrap_with_systemd_scope(
                bwrap_argv,
                memory_max=memory_max,
                cpu_quota=cpu_quota,
                tasks_max=tasks_max,
            )
            backend = "systemd+bwrap"

        returncode, stderr = _run_subprocess(argv, timeout_sec)
        elapsed = time.monotonic() - started

        if returncode != 0:
            snippet = stderr.strip()[:_STDERR_SNIPPET_CHARS] or "<no stderr>"
            raise SandboxExecutionError(
                f"sandboxed strategy exited with code {returncode} "
                f"(backend={backend}): {snippet}"
            )

        signals_path = out_dir / "signals.parquet"
        if not signals_path.is_file():
            snippet = stderr.strip()[:_STDERR_SNIPPET_CHARS] or "<no stderr>"
            raise SandboxExecutionError(
                f"sandboxed strategy produced no signals file (backend={backend}): {snippet}"
            )

        signals = pl.read_parquet(signals_path)

    return SandboxRunResult(
        signals=signals,
        backend=backend,
        elapsed_sec=elapsed,
        stderr=stderr,
    )


__all__ = [
    "SANDBOX_ENV",
    "WORKER_ENTRY_PATH",
    "SandboxError",
    "SandboxTimeoutError",
    "SandboxExecutionError",
    "SandboxRunResult",
    "build_bwrap_command",
    "detect_sandbox_capabilities",
    "run_strategy_in_sandbox",
]
