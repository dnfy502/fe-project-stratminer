"""Scorecard formatting: trial summaries, verification reports and IS/OOS decay.

Everything here renders plain Markdown strings so the same content can be
written to ``reports/`` and, later, pasted into a note or a PR. The formatting
is intentionally numeric-first: a reader should be able to skim a gate table and
see exactly which claim failed.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict
from pathlib import Path
from typing import Any

from ..types import BacktestResult, PerformanceMetrics, VerificationReport
from .runner import MiningSummary

__all__ = [
    "render_mining_summary_md",
    "render_verification_report_md",
    "render_holdout_comparison_md",
    "save_report_bundle",
]

_DASH = "-"

_COST_PROFILE_ORDER = ("gross", "statutory", "base", "stress")
_DELAY_ORDER = ("next_open", "next_close", "t2_open")


# ---------------------------------------------------------------------------
# Formatting helpers
# ---------------------------------------------------------------------------


def _slug(value: Any) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(value)).strip("._")
    return cleaned or "report"


def _num(value: Any, digits: int = 2) -> str:
    if value is None:
        return _DASH
    try:
        return f"{float(value):.{digits}f}"
    except (TypeError, ValueError):
        return _DASH


def _pct(value: Any, digits: int = 1) -> str:
    if value is None:
        return _DASH
    try:
        return f"{float(value) * 100.0:.{digits}f}%"
    except (TypeError, ValueError):
        return _DASH


def _metrics_row(label: str, metrics: PerformanceMetrics | None, columns: list[str]) -> str:
    if metrics is None:
        return f"| {label} | " + " | ".join([_DASH] * len(columns)) + " |"
    getters = {
        "cagr": lambda m: _pct(m.cagr),
        "sharpe": lambda m: _num(m.sharpe),
        "max_drawdown": lambda m: _pct(m.max_drawdown),
        "annual_turnover": lambda m: _num(m.annual_turnover),
        "num_trades": lambda m: str(int(m.num_trades)),
        "profit_factor": lambda m: _num(m.profit_factor),
        "win_rate": lambda m: _pct(m.win_rate),
        "total_return": lambda m: _pct(m.total_return),
    }
    cells = [getters.get(column, lambda m: _DASH)(metrics) for column in columns]
    return f"| {label} | " + " | ".join(cells) + " |"


def _table(headers: list[str], rows: list[str]) -> str:
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(["---"] * len(headers)) + " |",
    ]
    lines.extend(rows)
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Mining summary
# ---------------------------------------------------------------------------


def render_mining_summary_md(summary: MiningSummary) -> str:
    """Markdown summary of a Tier 1 mining sweep."""

    lines = [
        f"# Mining Summary — {summary.experiment_id}",
        "",
        f"- Trials logged: **{summary.n_trials_logged}**",
        f"- Effective independent trials ($N_{{\\text{{eff}}}}$): "
        f"**{_num(summary.n_eff)}**",
        f"- CSCV probability of backtest overfitting (PBO): **{_num(summary.pbo, 3)}**",
        f"- Elapsed: **{summary.elapsed_sec:.2f}s**",
        "",
        f"## Top {len(summary.top_trials)} Trials",
        "",
    ]
    if not summary.top_trials:
        lines.append("_No trials were logged._")
        return "\n".join(lines) + "\n"

    rows = []
    for rank, entry in enumerate(summary.top_trials, start=1):
        rows.append(
            "| {rank} | `{trial}` | {name} | {family} | {sharpe} | {cagr} | {dd} | "
            "{turnover} | {dsr} |".format(
                rank=rank,
                trial=entry["trial_id"],
                name=entry.get("strategy_name", ""),
                family=entry.get("family", ""),
                sharpe=_num(entry.get("sharpe")),
                cagr=_pct(entry.get("cagr")),
                dd=_pct(entry.get("max_drawdown")),
                turnover=_num(entry.get("annual_turnover")),
                dsr=_num(entry.get("dsr"), 3),
            )
        )
    lines.append(
        _table(
            [
                "#",
                "Trial",
                "Strategy",
                "Family",
                "Sharpe",
                "CAGR",
                "MaxDD",
                "Turnover",
                "DSR",
            ],
            rows,
        )
    )
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Verification report
# ---------------------------------------------------------------------------


def _verdict(report: VerificationReport) -> str:
    return "PASS" if report.overall_passed else "FAIL"


def render_verification_report_md(report: VerificationReport) -> str:
    """Full Tier 2 scorecard: verdict, costs, trimming, delay, regimes, gates."""

    lines = [
        f"# Verification Scorecard — {report.trial_id}",
        "",
        f"- **Strategy:** {report.strategy.name}",
        f"- **Family:** {report.strategy.family}",
        f"- **Rebalance / top-n:** {report.strategy.rebalance_freq} / "
        f"{report.strategy.top_n}",
        "",
        f"## Verdict: {_verdict(report)}",
        "",
        _table(
            ["Statistic", "Value"],
            [
                f"| Deflated Sharpe Ratio (DSR) | {_num(report.dsr, 3)} |",
                f"| Effective trials ($N_{{\\text{{eff}}}}$) | {_num(report.n_eff)} |",
                f"| CSCV PBO | {_num(report.pbo, 3)} |",
                f"| Causality Gate | {'PASS' if report.causality_passed else 'FAIL'} |",
            ],
        ),
        "",
        "## Cost Sensitivity",
        "",
    ]

    profiles = list(_COST_PROFILE_ORDER) + [
        name for name in report.cost_regime_metrics if name not in _COST_PROFILE_ORDER
    ]
    profile_rows = []
    for profile in profiles:
        metrics = report.cost_regime_metrics.get(profile)
        profile_rows.append(
            _metrics_row(
                f"`{profile}`",
                metrics,
                ["cagr", "sharpe", "max_drawdown", "annual_turnover", "num_trades"],
            )
        )
    lines.append(
        _table(
            ["Profile", "CAGR", "Sharpe", "MaxDD", "Turnover", "Trades"],
            profile_rows,
        )
    )

    lines.extend(["", "## Top-5% Best Trades Trimmed Comparison", ""])
    base_metrics = report.cost_regime_metrics.get("base")
    lines.append(
        _table(
            ["Metric", "Base (full)", "Trimmed top-5%"],
            [
                "| CAGR | {full} | {trimmed} |".format(
                    full=_pct(base_metrics.cagr) if base_metrics else _DASH,
                    trimmed=_pct(report.trimmed_metrics.cagr)
                    if report.trimmed_metrics
                    else _DASH,
                ),
                "| Sharpe | {full} | {trimmed} |".format(
                    full=_num(base_metrics.sharpe) if base_metrics else _DASH,
                    trimmed=_num(report.trimmed_metrics.sharpe)
                    if report.trimmed_metrics
                    else _DASH,
                ),
                "| Profit Factor | {full} | {trimmed} |".format(
                    full=_num(base_metrics.profit_factor) if base_metrics else _DASH,
                    trimmed=_num(report.trimmed_metrics.profit_factor)
                    if report.trimmed_metrics
                    else _DASH,
                ),
                "| Win Rate | {full} | {trimmed} |".format(
                    full=_pct(base_metrics.win_rate) if base_metrics else _DASH,
                    trimmed=_pct(report.trimmed_metrics.win_rate)
                    if report.trimmed_metrics
                    else _DASH,
                ),
            ],
        )
    )

    lines.extend(["", "## Execution Delay", ""])
    delay_rows = [
        _metrics_row(
            f"`{mode}`",
            report.delay_metrics.get(mode),
            ["cagr", "sharpe", "max_drawdown"],
        )
        for mode in _DELAY_ORDER
    ]
    lines.append(_table(["Fill mode", "CAGR", "Sharpe", "MaxDD"], delay_rows))

    lines.extend(["", "## Regime Breakdown", ""])
    lines.append(_render_regimes(report.regime_breakdown))

    lines.extend(["", "## Full Gate Checklist", ""])
    gate_rows = [
        f"| {gate.name} | {gate.status} | {gate.summary} |" for gate in report.gates
    ]
    lines.append(_table(["Gate", "Status", "Summary"], gate_rows))
    lines.append("")
    passed = sum(1 for gate in report.gates if gate.passed)
    lines.append(
        f"**Gates passed:** {passed}/{len(report.gates)}  •  "
        f"**Overall:** {_verdict(report)}"
    )
    return "\n".join(lines) + "\n"


def _render_regimes(regimes: dict[str, Any]) -> str:
    if not regimes:
        return "_No regime data recorded._"

    blocks: list[str] = []
    years = regimes.get("years") or {
        key: value
        for key, value in regimes.items()
        if isinstance(key, str) and key.isdigit() and isinstance(value, dict)
    }
    if years:
        rows = []
        for year in sorted(years):
            stats = years[year]
            rows.append(
                "| {year} | {cagr} | {sharpe} | {dd} | {days} |".format(
                    year=year,
                    cagr=_pct(stats.get("cagr")),
                    sharpe=_num(stats.get("sharpe")),
                    dd=_pct(stats.get("max_drawdown")),
                    days=int(stats.get("n_days", 0) or 0),
                )
            )
        blocks.append(_table(["Year", "CAGR", "Sharpe", "MaxDD", "Days"], rows))

    market_regimes = regimes.get("regimes") or {}
    if market_regimes:
        rows = []
        for label in ("bull", "bear_sideways"):
            stats = market_regimes.get(label)
            if not stats:
                continue
            rows.append(
                "| {label} | {cagr} | {sharpe} | {dd} | {days} |".format(
                    label=label,
                    cagr=_pct(stats.get("cagr")),
                    sharpe=_num(stats.get("sharpe")),
                    dd=_pct(stats.get("max_drawdown")),
                    days=int(stats.get("n_days", 0) or 0),
                )
            )
        if rows:
            blocks.append("")
            blocks.append(_table(["Regime", "CAGR", "Sharpe", "MaxDD", "Days"], rows))
    return "\n".join(blocks) if blocks else "_No regime data recorded._"


# ---------------------------------------------------------------------------
# IS vs OOS holdout comparison
# ---------------------------------------------------------------------------


def _find_train_report(
    trial_id: str, train_reports: list[VerificationReport]
) -> VerificationReport | None:
    for report in train_reports:
        if report.trial_id == trial_id:
            return report
    return None


def render_holdout_comparison_md(
    experiment_id: str,
    train_reports: list[VerificationReport],
    holdout_results: list[BacktestResult],
) -> str:
    """In-sample (train, base) vs out-of-sample (holdout, base) decay table."""

    lines = [
        f"# Holdout Comparison — {experiment_id}",
        "",
        "In-sample results come from the Tier 2 train run; out-of-sample results "
        "come from the frozen holdout panel evaluated with the same cost profile "
        "(base unless overridden).",
        "",
    ]
    if not holdout_results:
        lines.append("_No holdout runs recorded._")
        return "\n".join(lines) + "\n"

    rows = []
    for result in holdout_results:
        oos = result.metrics
        report = _find_train_report(result.trial_id, train_reports)
        if report is not None:
            train = report.cost_regime_metrics.get(result.cost_profile)
            if train is None:
                train = report.cost_regime_metrics.get("base")
        else:
            train = None
        is_sharpe = train.sharpe if train else None
        is_cagr = train.cagr if train else None
        delta_sharpe = (
            oos.sharpe - is_sharpe if is_sharpe is not None else None
        )
        decay = (
            (oos.sharpe - is_sharpe) / abs(is_sharpe)
            if is_sharpe not in (None, 0.0)
            else None
        )
        delta_cagr = oos.cagr - is_cagr if is_cagr is not None else None
        rows.append(
            f"| `{result.trial_id}` | {result.strategy.name} | {_num(is_sharpe)} | "
            f"{_num(oos.sharpe)} | {_num(delta_sharpe)} | {_pct(decay)} | "
            f"{_pct(is_cagr)} | {_pct(oos.cagr)} | {_pct(delta_cagr)} |"
        )
    lines.append(
        _table(
            [
                "Trial",
                "Strategy",
                "IS Sharpe",
                "OOS Sharpe",
                "Δ Sharpe",
                "Sharpe Decay",
                "IS CAGR",
                "OOS CAGR",
                "Δ CAGR",
            ],
            rows,
        )
    )
    lines.extend(
        [
            "",
            "**Reading the table:** a large negative `Δ Sharpe` with a positive "
            "in-sample Sharpe is the signature of an overfit candidate. A negative "
            "`Sharpe Decay` magnitude above 50% should be treated as a failure "
            "regardless of the raw OOS number.",
        ]
    )
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Bundle writer
# ---------------------------------------------------------------------------


def save_report_bundle(
    reports_dir: Path,
    experiment_id: str,
    *,
    mining_summary: MiningSummary | None = None,
    verification_reports: list[VerificationReport] | None = None,
    holdout_results: list[BacktestResult] | None = None,
) -> Path:
    """Write Markdown + JSON artifacts under ``reports_dir / experiment_id``."""

    target = Path(reports_dir) / _slug(experiment_id)
    target.mkdir(parents=True, exist_ok=True)

    if mining_summary is not None:
        (target / "mining_summary.md").write_text(
            render_mining_summary_md(mining_summary), encoding="utf-8"
        )
        (target / "mining_summary.json").write_text(
            json.dumps(asdict(mining_summary), indent=2, default=str),
            encoding="utf-8",
        )

    reports = list(verification_reports or [])
    for report in reports:
        stem = f"verification_{_slug(report.trial_id)}"
        (target / f"{stem}.md").write_text(
            render_verification_report_md(report), encoding="utf-8"
        )
        (target / f"{stem}.json").write_text(
            json.dumps(report.model_dump(mode="json"), indent=2), encoding="utf-8"
        )

    if holdout_results is not None:
        results = list(holdout_results)
        (target / "holdout_comparison.md").write_text(
            render_holdout_comparison_md(experiment_id, reports, results),
            encoding="utf-8",
        )
        (target / "holdout_results.json").write_text(
            json.dumps([result.model_dump(mode="json") for result in results], indent=2),
            encoding="utf-8",
        )

    return target
