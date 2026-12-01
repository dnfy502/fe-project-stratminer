"""Static AST guard for mined strategy source files.

Mining generates code, so every candidate is treated as hostile before it is
executed. The guard is deliberately allowlist-first: only a small set of numeric
/ dataframe packages may be imported, dangerous builtins and CPython
introspection dunders are rejected, and the candidate must expose the
``generate_signals(panel, params)`` entry point.

This is a *defence in depth* layer. It cannot make arbitrary Python safe on its
own, which is why the process is also executed inside a bubblewrap sandbox (see
:mod:`stratminer.sandbox.bwrap_runner`).
"""

from __future__ import annotations

import ast
from dataclasses import dataclass, field

# Top-level package names a strategy may import. Submodules are allowed as long
# as their root package is listed here (``scipy.stats``, ``collections.abc``).
ALLOWED_IMPORTS: frozenset[str] = frozenset(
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

# Builtins that escape the numeric computation box.
BANNED_CALLS: frozenset[str] = frozenset(
    {
        "eval",
        "exec",
        "compile",
        "open",
        "__import__",
        "getattr",
        "setattr",
        "delattr",
        "globals",
        "locals",
        "vars",
        "breakpoint",
        "input",
        "memoryview",
    }
)

# CPython introspection hooks used to climb from a value back to the runtime.
BANNED_DUNDERS: frozenset[str] = frozenset(
    {
        "__class__",
        "__bases__",
        "__base__",
        "__subclasses__",
        "__mro__",
        "__globals__",
        "__builtins__",
        "__code__",
        "__closure__",
        "__dict__",
        "__loader__",
        "__spec__",
        "__import__",
    }
)

ENTRY_POINT = "generate_signals"


@dataclass(frozen=True)
class ASTValidationResult:
    """Outcome of validating one candidate source file."""

    ok: bool
    violations: list[str] = field(default_factory=list)


class SandboxViolationError(RuntimeError):
    """Raised when candidate source fails static validation.

    Carries the individual violations so callers can log or display them.
    """

    def __init__(self, violations: list[str]) -> None:
        self.violations: list[str] = list(violations)
        joined = "; ".join(self.violations) if self.violations else "unknown violation"
        super().__init__(f"strategy source rejected by AST guard: {joined}")


class _GuardVisitor(ast.NodeVisitor):
    """Collects violations from a parsed module."""

    def __init__(self) -> None:
        self._violations: list[str] = []
        self._seen: set[str] = set()

    @property
    def violations(self) -> list[str]:
        return self._violations

    def _add(self, node: ast.AST, message: str) -> None:
        line = getattr(node, "lineno", None)
        prefix = f"line {line}: " if line is not None else ""
        text = f"{prefix}{message}"
        if text not in self._seen:
            self._seen.add(text)
            self._violations.append(text)

    # -- imports ---------------------------------------------------------
    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            root = alias.name.split(".", 1)[0]
            if root not in ALLOWED_IMPORTS:
                self._add(node, f"import of '{alias.name}' is not allowed")
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if node.level:
            self._add(node, "relative imports are not allowed")
        elif node.module is None:
            self._add(node, "malformed relative import is not allowed")
        else:
            root = node.module.split(".", 1)[0]
            if root not in ALLOWED_IMPORTS:
                self._add(node, f"import from '{node.module}' is not allowed")
        self.generic_visit(node)

    # -- expressions -----------------------------------------------------
    def visit_Call(self, node: ast.Call) -> None:
        func = node.func
        if isinstance(func, ast.Attribute) and func.attr in BANNED_CALLS:
            self._add(node, f"call to banned function '{func.attr}'")
        self.generic_visit(node)

    def visit_Attribute(self, node: ast.Attribute) -> None:
        if node.attr in BANNED_DUNDERS:
            self._add(node, f"access to banned attribute '{node.attr}'")
        self.generic_visit(node)

    def visit_Name(self, node: ast.Name) -> None:
        if node.id in BANNED_CALLS:
            self._add(node, f"reference to banned builtin '{node.id}'")
        elif node.id in BANNED_DUNDERS:
            self._add(node, f"reference to banned name '{node.id}'")
        self.generic_visit(node)


def validate_strategy_source(
    source: str,
    *,
    require_generate_signals: bool = True,
) -> ASTValidationResult:
    """Validate a candidate strategy's source text without executing it.

    Args:
        source: Full Python source of the candidate module.
        require_generate_signals: When true, a top-level ``generate_signals``
            function definition must be present.

    Returns:
        An :class:`ASTValidationResult`; ``ok`` is ``True`` only when no
        violation was found and the entry point requirement is satisfied.
    """
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        location = f"line {exc.lineno}" if exc.lineno else "unknown line"
        return ASTValidationResult(
            ok=False,
            violations=[f"syntax error at {location}: {exc.msg}"],
        )

    visitor = _GuardVisitor()
    visitor.visit(tree)
    violations = list(visitor.violations)

    if require_generate_signals and not any(
        isinstance(node, ast.FunctionDef) and node.name == ENTRY_POINT for node in tree.body
    ):
        violations.append(f"missing top-level function '{ENTRY_POINT}(panel, params)'")

    return ASTValidationResult(ok=not violations, violations=violations)


__all__ = [
    "ALLOWED_IMPORTS",
    "BANNED_CALLS",
    "BANNED_DUNDERS",
    "ENTRY_POINT",
    "ASTValidationResult",
    "SandboxViolationError",
    "validate_strategy_source",
]
