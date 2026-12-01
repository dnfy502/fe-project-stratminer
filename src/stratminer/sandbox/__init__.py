"""Sandboxed execution of untrusted, machine-generated strategy code.

Wave 3A provides two layers of defence: a static AST guard
(:mod:`stratminer.sandbox.ast_guard`) and a bubblewrap process sandbox
(:mod:`stratminer.sandbox.bwrap_runner`) that only ever sees the train panel.
"""

from __future__ import annotations

from stratminer.sandbox.ast_guard import (
    ALLOWED_IMPORTS,
    BANNED_CALLS,
    BANNED_DUNDERS,
    ASTValidationResult,
    SandboxViolationError,
    validate_strategy_source,
)
from stratminer.sandbox.bwrap_runner import (
    SandboxError,
    SandboxExecutionError,
    SandboxRunResult,
    SandboxTimeoutError,
    build_bwrap_command,
    detect_sandbox_capabilities,
    run_strategy_in_sandbox,
)

__all__ = [
    "ALLOWED_IMPORTS",
    "BANNED_CALLS",
    "BANNED_DUNDERS",
    "ASTValidationResult",
    "SandboxError",
    "SandboxExecutionError",
    "SandboxRunResult",
    "SandboxTimeoutError",
    "SandboxViolationError",
    "build_bwrap_command",
    "detect_sandbox_capabilities",
    "run_strategy_in_sandbox",
    "validate_strategy_source",
]
