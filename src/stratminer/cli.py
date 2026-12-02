"""Command-line entrypoint for stratminer.

The CLI is a thin shell over the library: every subcommand validates config,
loads the *physical* split it is allowed to see, calls one orchestrator
function, and prints a compact Rich summary. Heavy imports (numba, sklearn,
sandbox) happen lazily so ``stratminer --help`` stays instant.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from collections.abc import Sequence
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import polars as pl
from rich.console import Console
from rich.table import Table

from . import __version__
from .config import (
    get_data_dirs,
    get_project_root,
    load_costs_config,
    load_dotenv_if_present,
    load_experiment_config,
)
from .types import EQUITY_PANEL_COLUMNS, ExperimentConfig, StrategySpec, VerificationReport

COMMANDS = (
    "status",
    "ingest",
    "etl",
    "mine",
    "verify",
    "holdout",
    "history",
    "inspect",
    "scaffold-candidate",
    "signal-compare",
    "dashboard",
    "feedback",
    "kite-test",
    "kite-backfill",
)

console = Console()

_BENCHMARK_INDEX_NAME = "Nifty 50"


# ---------------------------------------------------------------------------
# Path helpers
# ---------------------------------------------------------------------------


def _resolve_config(value: str | None) -> Path | None:
    return Path(value) if value else None


def _split_dir(splits_dir: Path, name: str, experiment: ExperimentConfig) -> Path:
    if name == "train":
        start, end = experiment.train_start, experiment.train_end
    else:
        start, end = experiment.holdout_start, experiment.holdout_end
    return splits_dir / f"{name}_{start.isoformat()}_{end.isoformat()}"


def _split_panel_path(splits_dir: Path, name: str, experiment: ExperimentConfig) -> Path:
    return _split_dir(splits_dir, name, experiment) / "equity_daily.parquet"


def _load_split(
    splits_dir: Path, name: str, experiment: ExperimentConfig
) -> pl.DataFrame:
    path = _split_panel_path(splits_dir, name, experiment)
    if not path.is_file():
        raise FileNotFoundError(
            f"{name} split not found at {path}; run `stratminer etl` first"
        )
    return pl.read_parquet(path)


def _benchmark_series(
    indices_path: Path, dates: list[date]
) -> tuple[list[date], list[float]] | None:
    """Return the Nifty 50 close series aligned to ``dates`` (if available)."""

    if not indices_path.is_file():
        return None
    frame = pl.read_parquet(indices_path)
    if "index_name" not in frame.columns or "close" not in frame.columns:
        return None
    frame = frame.filter(pl.col("index_name") == _BENCHMARK_INDEX_NAME)
    if frame.is_empty():
        return None
    lookup = {
        row["trade_date"]: float(row["close"])
        for row in frame.select(["trade_date", "close"]).iter_rows(named=True)
        if row["close"] is not None
    }
    aligned_dates: list[date] = []
    aligned_closes: list[float] = []
    for when in dates:
        close = lookup.get(when)
        if close is not None:
            aligned_dates.append(when)
            aligned_closes.append(close)
    if len(aligned_dates) < 2:
        return None
    return aligned_dates, aligned_closes


def _benchmark_returns(
    indices_path: Path, panel_dates: list[date]
) -> tuple[list[date], list[float], Any] | None:
    """Daily benchmark returns aligned to the panel's own date grid."""

    import numpy as np

    series = _benchmark_series(indices_path, panel_dates)
    if series is None:
        return None
    bench_dates, closes = series
    close_by_date = dict(zip(bench_dates, closes, strict=True))
    returns: list[float] = []
    usable_dates: list[date] = []
    previous: float | None = None
    for when in panel_dates:
        close = close_by_date.get(when)
        if close is None:
            returns.append(0.0)
            usable_dates.append(when)
            continue
        returns.append(0.0 if previous is None else close / previous - 1.0)
        usable_dates.append(when)
        previous = close
    return usable_dates, closes, np.asarray(returns, dtype=float)


def _panel_dates(panel: pl.DataFrame) -> list[date]:
    return sorted(panel["trade_date"].unique().to_list())


# ---------------------------------------------------------------------------
# status
# ---------------------------------------------------------------------------


def _registry_counts(db_path: Path) -> dict[str, Any]:
    if not db_path.is_file():
        return {
            "experiments": 0,
            "trials": 0,
            "verifications": 0,
            "holdout_runs": 0,
            "frozen": 0,
        }
    counts: dict[str, Any] = {}
    with sqlite3.connect(str(db_path)) as conn:
        for label, query in (
            ("experiments", "SELECT COUNT(*) FROM experiments"),
            ("trials", "SELECT COUNT(*) FROM trials"),
            ("verifications", "SELECT COUNT(*) FROM verifications"),
            ("holdout_runs", "SELECT COUNT(*) FROM holdout_runs"),
            ("frozen", "SELECT COUNT(*) FROM experiments WHERE frozen_at IS NOT NULL"),
        ):
            try:
                counts[label] = int(conn.execute(query).fetchone()[0])
            except sqlite3.Error:
                counts[label] = 0
    return counts


def _cmd_status(args: argparse.Namespace) -> int:
    from .ingest import is_kite_configured
    from .sandbox import detect_sandbox_capabilities

    root = get_project_root()
    dirs = get_data_dirs(root)

    console.rule("stratminer status")
    info = Table(title="Environment", show_header=False)
    info.add_row("Project root", str(root))
    info.add_row("Python", sys.version.split()[0])
    info.add_row("Version", __version__)
    console.print(info)

    try:
        experiment = load_experiment_config(_resolve_config(args.config))
    except (FileNotFoundError, ValueError) as exc:
        console.print(f"[red]experiment config error:[/red] {exc}")
        return 1

    split_table = Table(title=f"Data splits — {experiment.experiment_id}")
    split_table.add_column("Split")
    split_table.add_column("Window")
    split_table.add_column("Panel")
    split_table.add_column("Present")
    for name in ("train", "holdout"):
        window = (
            f"{experiment.train_start} → {experiment.train_end}"
            if name == "train"
            else f"{experiment.holdout_start} → {experiment.holdout_end}"
        )
        path = _split_panel_path(dirs["splits"], name, experiment)
        split_table.add_row(
            name, window, str(path), "yes" if path.is_file() else "no"
        )
    console.print(split_table)

    caps = detect_sandbox_capabilities()
    sandbox_table = Table(title="Sandbox capabilities")
    sandbox_table.add_column("Capability")
    sandbox_table.add_column("Available")
    for key, value in caps.items():
        sandbox_table.add_row(key, "yes" if value else "no")
    console.print(sandbox_table)

    registry = _registry_counts(dirs["registry"] / "trials.sqlite")
    reg_table = Table(title="Registry")
    reg_table.add_column("Metric")
    reg_table.add_column("Count")
    for key in ("experiments", "trials", "verifications", "holdout_runs", "frozen"):
        reg_table.add_row(key, str(registry[key]))
    console.print(reg_table)

    kite = "configured" if is_kite_configured() else "not configured (optional)"
    console.print(f"Kite Connect: {kite}")
    return 0


# ---------------------------------------------------------------------------
# ingest
# ---------------------------------------------------------------------------


def _cmd_ingest(args: argparse.Namespace) -> int:
    from .ingest import DEFAULT_KINDS, NseDownloader

    start = _parse_date(args.start, "--start")
    end = _parse_date(args.end, "--end")
    dirs = get_data_dirs()
    raw_dir = Path(args.raw_dir) if args.raw_dir else dirs["raw"]
    kinds = list(args.kinds) if args.kinds else list(DEFAULT_KINDS)

    console.print(f"Downloading NSE archives {start} → {end} into [cyan]{raw_dir}[/cyan]")
    with NseDownloader(raw_dir, rate_limit_sec=args.rate_limit) as downloader:
        records = downloader.download_range(start, end, kinds)

    counts = {"downloaded": 0, "skipped": 0, "holiday": 0, "unavailable": 0, "not_applicable": 0}
    for record in records:
        counts[record.status] = counts.get(record.status, 0) + 1
    table = Table(title="Ingest summary")
    table.add_column("Status")
    table.add_column("Files")
    for status, count in sorted(counts.items()):
        if count:
            table.add_row(status, str(count))
    table.add_row("total", str(len(records)))
    console.print(table)
    return 0


# ---------------------------------------------------------------------------
# etl
# ---------------------------------------------------------------------------


def _cmd_etl(args: argparse.Namespace) -> int:
    from .ingest import run_etl

    dirs = get_data_dirs()
    try:
        experiment = load_experiment_config(_resolve_config(args.config))
    except (FileNotFoundError, ValueError) as exc:
        console.print(f"[red]experiment config error:[/red] {exc}")
        return 1

    console.print(f"Running ETL for [cyan]{experiment.experiment_id}[/cyan] …")
    try:
        summary = run_etl(dirs["raw"], dirs["curated"], dirs["splits"], experiment)
    except (FileNotFoundError, ValueError) as exc:
        console.print(f"[red]ETL failed:[/red] {exc}")
        return 1

    table = Table(title="ETL summary")
    table.add_column("Item")
    table.add_column("Value")
    table.add_row("panel rows", str(summary.get("panel_rows", 0)))
    table.add_row("panel columns", str(summary.get("panel_columns", 0)))
    table.add_row("curated", str(summary.get("curated", "")))
    table.add_row("security master rows", str(summary.get("security_master_rows", 0)))
    table.add_row("corporate action rows", str(summary.get("corporate_action_rows", 0)))
    table.add_row("audit rows", str(summary.get("audit_rows", 0)))
    splits = summary.get("splits") or {}
    for name in ("train", "holdout"):
        detail = splits.get(name) or {}
        table.add_row(
            f"{name} split rows",
            f"{detail.get('rows', 0)} ({detail.get('min_date')} → {detail.get('max_date')})",
        )
    console.print(table)
    return 0


# ---------------------------------------------------------------------------
# mine
# ---------------------------------------------------------------------------


def _mining_table(title: str, top_trials: list[dict[str, Any]]) -> Table:
    table = Table(title=title)
    for column in (
        "#",
        "Trial",
        "Strategy",
        "Family",
        "Sharpe",
        "CAGR",
        "MaxDD",
        "Exposure",
        "AvgNames",
        "DSR",
    ):
        table.add_column(column)
    for rank, entry in enumerate(top_trials, start=1):
        table.add_row(
            str(rank),
            entry.get("trial_id", ""),
            entry.get("strategy_name", ""),
            entry.get("family", ""),
            _fmt_num(entry.get("sharpe")),
            _fmt_pct(entry.get("cagr")),
            _fmt_pct(entry.get("max_drawdown")),
            _fmt_pct(entry.get("exposure")),
            _fmt_num(entry.get("avg_names_held"), 1),
            _fmt_num(entry.get("dsr"), 3),
        )
    return table


def _cmd_mine(args: argparse.Namespace) -> int:
    from .mining import (
        MiningSummary,
        run_custom_candidate_file,
        run_mining_sweep,
        save_report_bundle,
    )
    from .registry import RegistryFrozenError, TrialRegistry

    dirs = get_data_dirs()
    try:
        experiment = load_experiment_config(_resolve_config(args.config))
    except (FileNotFoundError, ValueError) as exc:
        console.print(f"[red]experiment config error:[/red] {exc}")
        return 1
    costs = load_costs_config()

    try:
        train_panel = _load_split(dirs["splits"], "train", experiment)
    except FileNotFoundError as exc:
        console.print(f"[red]{exc}[/red]")
        return 1

    panel_dates = _panel_dates(train_panel)
    benchmark = _benchmark_returns(
        _split_dir(dirs["splits"], "train", experiment) / "indices_daily.parquet",
        panel_dates,
    )
    benchmark_returns = benchmark[2] if benchmark is not None else None

    registry = TrialRegistry(dirs["registry"])
    try:
        if args.candidate:
            candidate = Path(args.candidate)
            try:
                params = json.loads(args.params or "{}")
            except ValueError as exc:
                console.print(f"[red]--params must be valid JSON:[/red] {exc}")
                return 1
            if not isinstance(params, dict):
                console.print("[red]--params must be a JSON object[/red]")
                return 1
            spec = StrategySpec(
                name=args.name or candidate.stem or "custom_candidate",
                family=args.family or "custom",
                params=params,
                rebalance_freq=args.rebalance,
                top_n=args.top_n,
                weighting=args.weighting,
                max_weight=args.max_weight,
                min_holding_days=args.min_holding_days,
                rebalance_deadband=args.rebalance_deadband,
            )
            result = run_custom_candidate_file(
                candidate,
                _split_panel_path(dirs["splits"], "train", experiment),
                spec,
                experiment,
                costs,
                registry,
                use_sandbox=not args.no_sandbox,
                hypothesis=args.hypothesis or "",
                reports_dir=dirs["reports"],
                island=args.island,
                agent=args.agent,
            )
            summary = MiningSummary(
                experiment_id=experiment.experiment_id,
                n_trials_logged=len(registry.list_trials(experiment.experiment_id)),
                n_eff=None,
                pbo=None,
                top_trials=[
                    {
                        "trial_id": result.trial_id,
                        "strategy_name": result.strategy.name,
                        "family": result.strategy.family,
                        "sharpe": result.metrics.sharpe,
                        "cagr": result.metrics.cagr,
                        "max_drawdown": result.metrics.max_drawdown,
                        "annual_turnover": result.metrics.annual_turnover,
                        "exposure": result.metrics.exposure,
                        "avg_names_held": float(
                            result.metadata.get("avg_names_held", 0.0)
                        ),
                        "dsr": None,
                    }
                ],
                elapsed_sec=0.0,
            )
        else:
            summary = run_mining_sweep(
                train_panel,
                experiment,
                costs,
                registry,
                families=args.families,
                max_trials=args.max_trials,
                seed=args.seed,
                benchmark_returns=benchmark_returns,
            )
    except RegistryFrozenError as exc:
        console.print(f"[red]{exc}[/red]")
        return 1
    finally:
        registry.close()

    bundle = save_report_bundle(
        dirs["reports"], experiment.experiment_id, mining_summary=summary
    )
    console.print(
        f"Trials logged: [bold]{summary.n_trials_logged}[/bold] | "
        f"N_eff: {_fmt_num(summary.n_eff)} | PBO: {_fmt_num(summary.pbo, 3)} | "
        f"elapsed: {summary.elapsed_sec:.2f}s"
    )
    console.print(_mining_table("Top trials", summary.top_trials))
    if args.candidate:
        max_corr = result.metadata.get("max_corr_with_existing")
        most_similar = result.metadata.get("most_similar_trial_id")
        if max_corr is None:
            console.print("Max correlation vs existing trials: - (no comparable prior trial)")
        else:
            detail = f"{float(max_corr):.3f}"
            if most_similar:
                detail += f" (closest: {most_similar})"
            if bool(result.metadata.get("is_clone_warning")):
                console.print(
                    f"[bold yellow]⚠ CLONE WARNING: max correlation vs existing "
                    f"trials {detail} ≥ 0.85[/bold yellow]"
                )
            else:
                console.print(f"Max correlation vs existing trials: {detail}")
    console.print(f"Report bundle: [cyan]{bundle}[/cyan]")
    return 0


# ---------------------------------------------------------------------------
# verify
# ---------------------------------------------------------------------------


def _cmd_verify(args: argparse.Namespace) -> int:
    from .mining import save_report_bundle, verify_top_candidates
    from .registry import TrialRegistry
    from .strategies import STRATEGY_REGISTRY

    dirs = get_data_dirs()
    try:
        experiment = load_experiment_config(_resolve_config(args.config))
    except (FileNotFoundError, ValueError) as exc:
        console.print(f"[red]experiment config error:[/red] {exc}")
        return 1
    costs = load_costs_config()

    try:
        train_panel = _load_split(dirs["splits"], "train", experiment)
    except FileNotFoundError as exc:
        console.print(f"[red]{exc}[/red]")
        return 1

    benchmark = _benchmark_series(
        _split_dir(dirs["splits"], "train", experiment) / "indices_daily.parquet",
        _panel_dates(train_panel),
    )
    benchmark_dates = benchmark[0] if benchmark is not None else None
    benchmark_closes = benchmark[1] if benchmark is not None else None

    registry = TrialRegistry(dirs["registry"])
    try:
        trial_ids = list(args.trial_id or [])
        if not trial_ids:
            tier1 = registry.list_trials(experiment.experiment_id, tier="tier1_vectorized")
            if not tier1:
                console.print("[red]No Tier 1 trials logged; run `stratminer mine` first.[/red]")
                return 1
            known = [
                trial
                for trial in tier1
                if trial["strategy_family"] in STRATEGY_REGISTRY
            ]
            ranked = sorted(
                known or tier1,
                key=lambda trial: float(trial["metrics"].get("sharpe", 0.0)),
                reverse=True,
            )
            trial_ids = [
                trial["trial_id"] for trial in ranked[: max(int(args.top_k), 1)]
            ]

        reports = verify_top_candidates(
            train_panel,
            experiment,
            costs,
            registry,
            trial_ids=trial_ids,
            top_k=args.top_k,
            benchmark_dates=benchmark_dates,
            benchmark_closes=benchmark_closes,
            use_sandbox_for_custom=not args.no_sandbox,
            reports_dir=dirs["reports"],
        )
    finally:
        registry.close()

    bundle = save_report_bundle(
        dirs["reports"], experiment.experiment_id, verification_reports=reports
    )

    table = Table(title="Verification gates")
    table.add_column("Trial")
    table.add_column("Overall")
    table.add_column("DSR")
    table.add_column("N_eff")
    table.add_column("PBO")
    table.add_column("Gates")
    for report in reports:
        passed = sum(1 for gate in report.gates if gate.passed)
        table.add_row(
            report.trial_id,
            "PASS" if report.overall_passed else "FAIL",
            _fmt_num(report.dsr, 3),
            _fmt_num(report.n_eff),
            _fmt_num(report.pbo, 3),
            f"{passed}/{len(report.gates)}",
        )
    console.print(table)
    console.print(f"Report bundle: [cyan]{bundle}[/cyan]")
    return 0


# ---------------------------------------------------------------------------
# holdout
# ---------------------------------------------------------------------------


def _cmd_holdout(args: argparse.Namespace) -> int:
    from .mining import evaluate_holdout, save_report_bundle
    from .registry import HoldoutAccessError, TrialRegistry

    dirs = get_data_dirs()
    try:
        experiment = load_experiment_config(_resolve_config(args.config))
    except (FileNotFoundError, ValueError) as exc:
        console.print(f"[red]experiment config error:[/red] {exc}")
        return 1
    costs = load_costs_config()

    try:
        holdout_panel = _load_split(dirs["splits"], "holdout", experiment)
    except FileNotFoundError as exc:
        console.print(f"[red]{exc}[/red]")
        return 1

    trial_ids = list(args.trial_id or []) or None
    registry = TrialRegistry(dirs["registry"])
    try:
        try:
            results = evaluate_holdout(
                holdout_panel,
                experiment,
                costs,
                registry,
                trial_ids=trial_ids,
                freeze_now=args.freeze,
                cost_profile=args.cost_profile,
                use_sandbox_for_custom=not args.no_sandbox,
                reports_dir=dirs["reports"],
            )
        except HoldoutAccessError as exc:
            console.print(f"[red]{exc}[/red]")
            return 1
        except ValueError as exc:
            console.print(f"[red]{exc}[/red]")
            return 1

        train_reports = [
            VerificationReport.model_validate(entry["report"])
            for entry in registry.list_verifications(experiment.experiment_id)
        ]
    finally:
        registry.close()

    bundle = save_report_bundle(
        dirs["reports"],
        experiment.experiment_id,
        verification_reports=train_reports,
        holdout_results=results,
    )

    table = Table(title="Holdout results")
    table.add_column("Trial")
    table.add_column("Strategy")
    table.add_column("CAGR")
    table.add_column("Sharpe")
    table.add_column("MaxDD")
    table.add_column("Trades")
    for result in results:
        table.add_row(
            result.trial_id,
            result.strategy.name,
            _fmt_pct(result.metrics.cagr),
            _fmt_num(result.metrics.sharpe),
            _fmt_pct(result.metrics.max_drawdown),
            str(result.metrics.num_trades),
        )
    console.print(table)
    console.print(f"Report bundle: [cyan]{bundle}[/cyan]")
    return 0


# ---------------------------------------------------------------------------
# history / inspect / scaffold-candidate / kite tools
# ---------------------------------------------------------------------------


def _emit_json(payload: Any) -> None:
    sys.stdout.write(json.dumps(payload, indent=2, default=str) + "\n")


def _cmd_history(args: argparse.Namespace) -> int:
    from .mining import get_research_history
    from .registry import TrialRegistry

    dirs = get_data_dirs()
    try:
        experiment = load_experiment_config(_resolve_config(args.config))
    except (FileNotFoundError, ValueError) as exc:
        console.print(f"[red]experiment config error:[/red] {exc}")
        return 1

    registry = TrialRegistry(dirs["registry"])
    try:
        payload = get_research_history(
            experiment.experiment_id,
            registry,
            reports_dir=dirs["reports"],
            top=args.top,
        )
    finally:
        registry.close()

    if args.json:
        _emit_json(payload)
        return 0

    console.rule(f"Research history — {payload['experiment_id']}")
    info = Table(title="Search budget & statistics", show_header=False)
    info.add_column("Item")
    info.add_column("Value")
    info.add_row("Frozen", "yes" if payload["frozen"] else "no")
    info.add_row("Trial budget used", str(payload["trial_budget_used"]))
    info.add_row("Tier 1 trials", str(payload["n_tier1_trials"]))
    info.add_row("N_eff", _fmt_num(payload["n_eff"]))
    info.add_row("PBO", _fmt_num(payload["pbo"], 3))
    info.add_row(
        "Verified (pass/total)",
        f"{payload['n_verified_passed']}/{payload['n_verified']}",
    )
    info.add_row("Holdout runs", str(payload["n_holdout_runs"]))
    console.print(info)

    table = Table(title=f"Leaderboard (top {len(payload['leaderboard'])})")
    for column in (
        "#",
        "Trial",
        "Strategy",
        "Family",
        "Sharpe",
        "CAGR",
        "MaxDD",
        "DSR",
        "Verified",
        "Hypothesis",
    ):
        table.add_column(column)
    for entry in payload["leaderboard"]:
        verification = entry.get("verification") or {}
        table.add_row(
            str(entry["rank"]),
            entry["trial_id"],
            entry.get("strategy_name", ""),
            entry.get("family", ""),
            _fmt_num(entry.get("sharpe")),
            _fmt_pct(entry.get("cagr")),
            _fmt_pct(entry.get("max_drawdown")),
            _fmt_num(verification.get("dsr"), 3),
            "PASS" if verification.get("overall_passed") else "-",
            (entry.get("hypothesis") or "")[:60],
        )
    console.print(table)

    if payload["recent_hypotheses"]:
        hyp = Table(title="Recent hypotheses")
        hyp.add_column("Trial")
        hyp.add_column("Hypothesis")
        for entry in payload["recent_hypotheses"]:
            hyp.add_row(entry["trial_id"], entry.get("hypothesis", ""))
        console.print(hyp)

    if payload["recent_research_log"]:
        console.print(
            f"Research log: [cyan]{len(payload['recent_research_log'])}[/cyan] "
            f"recent entries under {dirs['reports'] / experiment.experiment_id}"
        )
    return 0


def _cmd_inspect(args: argparse.Namespace) -> int:
    from .mining import inspect_trial
    from .registry import TrialRegistry

    dirs = get_data_dirs()
    try:
        experiment = load_experiment_config(_resolve_config(args.config))
    except (FileNotFoundError, ValueError) as exc:
        console.print(f"[red]experiment config error:[/red] {exc}")
        return 1

    registry = TrialRegistry(dirs["registry"])
    try:
        payload = inspect_trial(experiment.experiment_id, args.trial_id, registry)
    finally:
        registry.close()

    if args.json:
        _emit_json(payload)
        return 0
    if not payload.get("found"):
        console.print(f"[red]{payload.get('error', 'trial not found')}[/red]")
        return 1

    trial = payload["trial"]
    console.rule(f"Trial inspect — {payload['trial_id']}")
    spec = Table(title="Strategy", show_header=False)
    spec.add_column("Field")
    spec.add_column("Value")
    for key in (
        "strategy_name",
        "family",
        "tier",
        "cost_profile",
        "fill_mode",
        "start_date",
        "end_date",
        "created_at",
    ):
        spec.add_row(key, str(trial.get(key)))
    spec.add_row("params", json.dumps((payload.get("strategy") or {}).get("params", {})))
    console.print(spec)

    candidate = payload["candidate"]
    if candidate.get("path"):
        cand = Table(title="Candidate snapshot", show_header=False)
        cand.add_column("Field")
        cand.add_column("Value")
        cand.add_row("path", str(candidate.get("path")))
        cand.add_row("exists", "yes" if candidate.get("exists") else "no")
        cand.add_row("source", str(candidate.get("source_name")))
        cand.add_row("sha256", str(candidate.get("sha256")))
        cand.add_row("hypothesis", str(candidate.get("hypothesis") or ""))
        console.print(cand)

    metrics = payload["tier1_metrics"]
    tier1 = Table(title="Tier 1 metrics", show_header=False)
    tier1.add_column("Metric")
    tier1.add_column("Value")
    for key in (
        "sharpe",
        "cagr",
        "max_drawdown",
        "annual_turnover",
        "num_trades",
        "win_rate",
        "profit_factor",
    ):
        tier1.add_row(key, _fmt_num(metrics.get(key), 4))
    console.print(tier1)

    verification = payload.get("verification")
    if verification is None:
        console.print("[yellow]No Tier 2 verification logged for this trial.[/yellow]")
        return 0

    summary = Table(title="Tier 2 verdict", show_header=False)
    summary.add_column("Metric")
    summary.add_column("Value")
    summary.add_row("Overall", "PASS" if verification["overall_passed"] else "FAIL")
    summary.add_row("DSR", _fmt_num(verification.get("dsr"), 3))
    summary.add_row("N_eff", _fmt_num(verification.get("n_eff")))
    summary.add_row("PBO", _fmt_num(verification.get("pbo"), 3))
    summary.add_row("Causality", "PASS" if verification["causality_passed"] else "FAIL")
    summary.add_row(
        "Gates",
        f"{verification['gates_passed']}/{verification['gate_count']}",
    )
    console.print(summary)

    costs = verification.get("cost_regime_metrics") or {}
    if costs:
        cost_table = Table(title="Cost sensitivity")
        for column in ("Profile", "CAGR", "Sharpe", "MaxDD", "Turnover"):
            cost_table.add_column(column)
        for profile, values in costs.items():
            cost_table.add_row(
                profile,
                _fmt_pct(values.get("cagr")),
                _fmt_num(values.get("sharpe")),
                _fmt_pct(values.get("max_drawdown")),
                _fmt_num(values.get("annual_turnover")),
            )
        console.print(cost_table)

    trimmed = verification.get("trimmed_metrics")
    if trimmed:
        console.print(
            "Top-5% trimmed: "
            f"CAGR {_fmt_pct(trimmed.get('cagr'))} | "
            f"Sharpe {_fmt_num(trimmed.get('sharpe'))} | "
            f"PF {_fmt_num(trimmed.get('profit_factor'))}"
        )

    delays = verification.get("delay_metrics") or {}
    if delays:
        delay_table = Table(title="Execution delay")
        delay_table.add_column("Fill mode")
        delay_table.add_column("CAGR")
        delay_table.add_column("Sharpe")
        delay_table.add_column("MaxDD")
        for mode, values in delays.items():
            delay_table.add_row(
                mode,
                _fmt_pct(values.get("cagr")),
                _fmt_num(values.get("sharpe")),
                _fmt_pct(values.get("max_drawdown")),
            )
        console.print(delay_table)

    regimes = verification.get("regime_breakdown") or {}
    year_stats = regimes.get("years") or {}
    market_stats = regimes.get("regimes") or {}
    if year_stats or market_stats:
        regime_table = Table(title="Regime breakdown")
        for column in ("Bucket", "CAGR", "Sharpe", "MaxDD", "Days"):
            regime_table.add_column(column)
        for year in sorted(year_stats):
            stats = year_stats[year]
            regime_table.add_row(
                str(year),
                _fmt_pct(stats.get("cagr")),
                _fmt_num(stats.get("sharpe")),
                _fmt_pct(stats.get("max_drawdown")),
                str(int(stats.get("n_days", 0) or 0)),
            )
        for label in ("bull", "bear_sideways"):
            stats = market_stats.get(label)
            if not stats:
                continue
            regime_table.add_row(
                label,
                _fmt_pct(stats.get("cagr")),
                _fmt_num(stats.get("sharpe")),
                _fmt_pct(stats.get("max_drawdown")),
                str(int(stats.get("n_days", 0) or 0)),
            )
        console.print(regime_table)

    gates = Table(title="Gate diagnostics")
    for column in ("Gate", "Status", "Summary"):
        gates.add_column(column)
    for status in ("PASS", "WARN", "FAIL"):
        for gate in payload["gate_diagnostics"].get(status, []):
            gates.add_row(
                str(gate.get("name")),
                "[green]PASS[/green]"
                if status == "PASS"
                else ("[yellow]WARN[/yellow]" if status == "WARN" else "[red]FAIL[/red]"),
                str(gate.get("summary", "")),
            )
    console.print(gates)
    return 0


def _scaffold_source(name: str) -> str:
    columns = tuple(EQUITY_PANEL_COLUMNS)
    columns_doc = "\n".join(f"    - {column}" for column in columns)
    columns_tuple = "(\n" + "".join(f'    "{column}",\n' for column in columns) + ")"
    return f'''"""Starter stratminer candidate: {name}.

Contract
--------
`generate_signals(panel, params) -> polars.DataFrame`

* Return exactly three columns: `trade_date`, `isin`, `signal` (Float64).
* `null` (or a non-positive value) means "no opinion" for that name/day.
* Use only backward-looking operations: `shift(k).over("isin")` with k >= 1,
  `rolling_*` windows, and cross-sectional `over("trade_date")`.
* Never index by absolute row position, read files, or touch the network.

Input panel columns ({len(columns)}):
{columns_doc}
"""

import polars as pl

EQUITY_PANEL_COLUMNS = {columns_tuple}


def generate_signals(panel, params):
    lookback = int(params.get("lookback", 20))
    min_history = int(params.get("min_history", lookback))

    frame = panel.sort(["isin", "trade_date"])
    close = pl.col("adj_close")
    momentum = close / close.shift(lookback).over("isin") - 1.0

    # Backward-looking bar count: rank within each ISIN by date.
    history = pl.col("trade_date").rank("dense").over("isin")
    tradable = pl.col("tradable_mask").cast(pl.Boolean, strict=False).fill_null(False)
    gate = (
        momentum.is_finite()
        & (momentum > 0.0)
        & (history > min_history)
        & tradable
    )

    return frame.select(
        pl.col("trade_date"),
        pl.col("isin"),
        pl.when(gate).then(momentum).otherwise(None).cast(pl.Float64).alias("signal"),
    )
'''


def _cmd_signal_compare(args: argparse.Namespace) -> int:
    """Read-only holding/return comparison between a logged trial and a candidate."""

    from .mining import compare_signals
    from .registry import TrialRegistry

    dirs = get_data_dirs()
    try:
        experiment = load_experiment_config(_resolve_config(args.config))
    except (FileNotFoundError, ValueError) as exc:
        console.print(f"[red]experiment config error:[/red] {exc}")
        return 1
    costs = load_costs_config()

    try:
        train_panel = _load_split(dirs["splits"], "train", experiment)
    except FileNotFoundError as exc:
        console.print(f"[red]{exc}[/red]")
        return 1

    params: dict[str, Any] | None = None
    if args.params:
        try:
            loaded = json.loads(args.params)
        except ValueError as exc:
            console.print(f"[red]--params must be valid JSON:[/red] {exc}")
            return 1
        if not isinstance(loaded, dict):
            console.print("[red]--params must be a JSON object[/red]")
            return 1
        params = loaded

    overrides = {
        "rebalance_freq": args.rebalance,
        "top_n": args.top_n,
        "weighting": args.weighting,
        "max_weight": args.max_weight,
        "min_holding_days": args.min_holding_days,
        "rebalance_deadband": args.rebalance_deadband,
    }

    registry = TrialRegistry(dirs["registry"])
    try:
        payload = compare_signals(
            args.trial_id,
            Path(args.candidate),
            train_panel,
            experiment,
            costs,
            registry,
            params=params,
            spec_overrides=overrides,
            use_sandbox=not args.no_sandbox,
        )
    except (FileNotFoundError, ValueError, OSError, RuntimeError) as exc:
        console.print(f"[red]signal compare failed:[/red] {exc}")
        return 1
    finally:
        registry.close()

    if args.json:
        _emit_json(payload)
        return 0

    table = Table(
        title=(
            f"Signal compare — {payload['trial_id']} vs "
            f"{Path(payload['candidate']).name}"
        )
    )
    table.add_column("Metric")
    table.add_column("Value")
    table.add_row("holding_jaccard", _fmt_num(payload.get("holding_jaccard"), 4))
    table.add_row("mean_abs_weight_diff", _fmt_num(payload.get("mean_abs_weight_diff"), 4))
    table.add_row("daily_return_corr", _fmt_num(payload.get("daily_return_corr"), 4))
    table.add_row("tier1_sharpe_a", _fmt_num(payload.get("tier1_sharpe_a"), 3))
    table.add_row("tier1_sharpe_b", _fmt_num(payload.get("tier1_sharpe_b"), 3))
    table.add_row("exposure_a", _fmt_pct(payload.get("exposure_a")))
    table.add_row("exposure_b", _fmt_pct(payload.get("exposure_b")))
    table.add_row("avg_names_held_a", _fmt_num(payload.get("avg_names_held_a"), 1))
    table.add_row("avg_names_held_b", _fmt_num(payload.get("avg_names_held_b"), 1))
    table.add_row("n_days", str(payload.get("n_days", 0)))
    console.print(table)
    return 0


def _cmd_scaffold_candidate(args: argparse.Namespace) -> int:
    from .sandbox import validate_strategy_source

    out = Path(args.out)
    name = args.name or out.stem or "my_strategy"
    source = _scaffold_source(name)
    validation = validate_strategy_source(source)
    if not validation.ok:
        console.print(f"[red]internal scaffold error:[/red] {validation.violations}")
        return 1
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(source, encoding="utf-8")
    console.print(f"Wrote candidate scaffold: [cyan]{out}[/cyan]")
    console.print(
        f"Next: `stratminer mine --candidate {out} --hypothesis \"...\"`"
    )
    return 0


def _cmd_dashboard(args: argparse.Namespace) -> int:
    """Launch the read-only research dashboard (loaded lazily)."""

    try:
        from .dashboard.server import serve_dashboard
    except Exception as exc:  # noqa: BLE001 - dashboard is an optional surface
        console.print(f"[red]Dashboard is not available:[/red] {exc}")
        return 1

    import inspect

    dirs = get_data_dirs()
    project_root = get_project_root()
    config_path = _resolve_config(args.config)
    try:
        parameters = inspect.signature(serve_dashboard).parameters
        accepts_kwargs = any(
            param.kind is inspect.Parameter.VAR_KEYWORD for param in parameters.values()
        )
    except (TypeError, ValueError):  # pragma: no cover - exotic callables
        parameters = {}
        accepts_kwargs = True

    kwargs: dict[str, Any] = {}
    for name, value in (("host", args.host), ("port", args.port)):
        if accepts_kwargs or name in parameters:
            kwargs[name] = value
    if accepts_kwargs or "config_path" in parameters:
        kwargs["config_path"] = config_path
    elif "config" in parameters:
        kwargs["config"] = config_path
    if accepts_kwargs or "registry_dir" in parameters:
        kwargs["registry_dir"] = dirs["registry"]
    if accepts_kwargs or "reports_dir" in parameters:
        kwargs["reports_dir"] = dirs["reports"]
    if accepts_kwargs or "project_root" in parameters:
        kwargs["project_root"] = project_root
    if accepts_kwargs or "experiment_id" in parameters:
        experiment_id: str | None = None
        if config_path is not None:
            try:
                experiment_id = load_experiment_config(config_path).experiment_id
            except (FileNotFoundError, ValueError) as exc:
                console.print(f"[red]experiment config error:[/red] {exc}")
                return 1
        kwargs["experiment_id"] = experiment_id

    console.print(
        f"Starting dashboard on [cyan]http://{args.host}:{args.port}[/cyan] "
        "(Ctrl+C to stop)"
    )
    try:
        serve_dashboard(**kwargs)
    except KeyboardInterrupt:
        console.print("Dashboard stopped.")
    except TypeError as exc:
        console.print(f"[red]Dashboard launch failed:[/red] {exc}")
        return 1
    return 0


def _cmd_feedback(args: argparse.Namespace) -> int:
    """Write or list agent feedback records (bugs, gate diagnoses, ideas)."""

    from .registry.feedback import append_feedback, load_feedback

    project_root = get_project_root()
    config_path = _resolve_config(args.config)
    experiment_id = "default"
    if config_path is not None:
        try:
            experiment_id = load_experiment_config(config_path).experiment_id
        except (FileNotFoundError, ValueError) as exc:
            console.print(f"[red]experiment config error:[/red] {exc}")
            return 1

    if args.list_mode:
        items = load_feedback(
            project_root,
            experiment_id=experiment_id if config_path is not None else None,
            island=args.island,
            agent=args.agent,
            category=args.category,
            limit=args.limit,
        )
        if args.json:
            _emit_json(items)
            return 0
        if not items:
            console.print("No feedback recorded yet.")
            return 0
        styles = {"low": "dim", "medium": "yellow", "high": "bright_red", "blocker": "bold red"}
        console.rule(f"Agent feedback — {len(items)} record(s)")
        for item in items:
            severity = str(item.get("severity") or "")
            trial = item.get("trial_id")
            console.print(
                f"[{styles.get(severity, '')}]{severity.upper()}[/] "
                f"[cyan]{item.get('category', '')}[/cyan] "
                f"[bold]{item.get('title', '')}[/bold]"
            )
            console.print(
                f"  [dim]{str(item.get('timestamp') or '')[:19].replace('T', ' ')} · "
                f"{item.get('island', '')} / {item.get('agent', '')}"
                f"{' · trial ' + str(trial) if trial else ''}[/dim]"
            )
            if item.get("detail"):
                console.print(f"  {item.get('detail')}")
        return 0

    missing = [
        flag
        for flag in ("island", "agent", "category", "title", "detail")
        if not getattr(args, flag)
    ]
    if missing:
        rendered = ", ".join("--" + name.replace("_", "-") for name in missing)
        console.print(f"[red]missing required feedback fields:[/red] {rendered}")
        return 2

    record = append_feedback(
        project_root,
        experiment_id=experiment_id,
        island=args.island,
        agent=args.agent,
        category=args.category,
        severity=args.severity,
        title=args.title,
        detail=args.detail,
        trial_id=args.trial_id,
    )
    if args.json:
        _emit_json(record)
        return 0
    console.print(
        f"[green]Feedback recorded[/green] [cyan]{record['feedback_id']}[/cyan] "
        f"({record['severity']} · {record['category']}) {record['title']}"
    )
    return 0


def _kite_error_text(exc: BaseException) -> str:
    """Return a secret-free error label.

    Only our own ``RuntimeError``/``ImportError`` messages are shown verbatim;
    third-party exceptions are reduced to their type name so a library cannot
    accidentally echo a token or request payload.
    """

    if isinstance(exc, (RuntimeError, ImportError)):
        return str(exc)
    return type(exc).__name__


def _cmd_kite_test(args: argparse.Namespace) -> int:
    from .ingest import (
        fetch_instrument_history,
        fetch_nse_instrument_tokens,
        get_kite_client,
    )

    console.rule("stratminer kite-test")
    cache_path = get_project_root() / ".kite_token_cache.json"
    try:
        kite = get_kite_client(cache_path=cache_path)
    except Exception as exc:  # noqa: BLE001 - surface a clean, secret-free message
        console.print(f"[red]Kite authentication failed:[/red] {_kite_error_text(exc)}")
        return 1

    try:
        tokens = fetch_nse_instrument_tokens(kite, ["RELIANCE"])
    except Exception as exc:  # noqa: BLE001
        console.print(f"[red]Instrument lookup failed:[/red] {_kite_error_text(exc)}")
        return 1
    token = tokens.get("RELIANCE")
    if token is None:
        console.print("[red]NSE:RELIANCE was not found in the instrument master.[/red]")
        return 1

    end = date.today()
    start = end - timedelta(days=10)
    try:
        frame = fetch_instrument_history(kite, token, start, end, interval="day")
    except Exception as exc:  # noqa: BLE001
        console.print(f"[red]History fetch failed:[/red] {_kite_error_text(exc)}")
        return 1

    rows = frame.height
    if rows:
        latest = frame.sort("date").tail(1).row(0, named=True)
        latest_date = latest.get("date")
        latest_close = latest.get("close")
    else:
        latest_date = None
        latest_close = None

    table = Table(title="Kite connectivity", show_header=False)
    table.add_column("Item")
    table.add_column("Value")
    table.add_row("Status", "OK" if rows else "EMPTY")
    table.add_row("Daily candle rows", str(rows))
    table.add_row("Latest date", str(latest_date))
    table.add_row("Latest close", _fmt_num(latest_close, 2))
    console.print(table)
    return 0 if rows else 1


def _cmd_kite_backfill(args: argparse.Namespace) -> int:
    from .ingest import (
        download_equity_backfill,
        fetch_nse_instrument_tokens,
        get_kite_client,
    )

    start = _parse_date(args.start, "--start")
    end = _parse_date(args.end, "--end")
    symbols = [part.strip().upper() for part in str(args.symbols).split(",") if part.strip()]
    if not symbols:
        console.print("[red]--symbols must list at least one NSE tradingsymbol[/red]")
        return 1

    dirs = get_data_dirs()
    cache_path = get_project_root() / ".kite_token_cache.json"
    try:
        kite = get_kite_client(cache_path=cache_path)
    except Exception as exc:  # noqa: BLE001
        console.print(f"[red]Kite authentication failed:[/red] {_kite_error_text(exc)}")
        return 1

    try:
        tokens = fetch_nse_instrument_tokens(kite, symbols)
    except Exception as exc:  # noqa: BLE001
        console.print(f"[red]Instrument lookup failed:[/red] {_kite_error_text(exc)}")
        return 1
    if not tokens:
        console.print("[red]None of the requested symbols exist in NSE instruments.[/red]")
        return 1

    out_dir = Path(args.out_dir) if args.out_dir else dirs["raw"] / "kite"
    try:
        written = download_equity_backfill(
            tokens,
            start,
            end,
            out_dir,
            interval=args.interval,
            kite_client=kite,
        )
    except Exception as exc:  # noqa: BLE001
        console.print(f"[red]Kite backfill failed:[/red] {_kite_error_text(exc)}")
        return 1

    table = Table(title="Kite backfill")
    table.add_column("Symbol")
    table.add_column("Status")
    table.add_column("File")
    for symbol in symbols:
        if symbol in written:
            table.add_row(symbol, "written", str(written[symbol]))
        elif symbol in tokens:
            table.add_row(symbol, "no rows", "-")
        else:
            table.add_row(symbol, "unknown symbol", "-")
    console.print(table)
    return 0


# ---------------------------------------------------------------------------
# Shared formatting / parsing
# ---------------------------------------------------------------------------


def _parse_date(value: str, flag: str) -> date:
    try:
        return date.fromisoformat(str(value))
    except ValueError as exc:
        raise SystemExit(f"{flag} must be YYYY-MM-DD, got {value!r}") from exc


def _fmt_num(value: Any, digits: int = 2) -> str:
    if value is None:
        return "-"
    try:
        return f"{float(value):.{digits}f}"
    except (TypeError, ValueError):
        return "-"


def _fmt_pct(value: Any, digits: int = 1) -> str:
    if value is None:
        return "-"
    try:
        return f"{float(value) * 100.0:.{digits}f}%"
    except (TypeError, ValueError):
        return "-"


# ---------------------------------------------------------------------------
# Parser
# ---------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="stratminer",
        description=(
            "Track 1 Indian NSE cash-equity strategy mining and verification. "
            "Two-stage: fast Tier 1 mining, exact Tier 2 verification."
        ),
    )
    parser.add_argument("--version", action="version", version=f"stratminer {__version__}")
    subparsers = parser.add_subparsers(dest="command", metavar="COMMAND")

    status = subparsers.add_parser("status", help="show environment, splits and registry state")
    status.add_argument("--config", help="experiment config path")
    status.set_defaults(func=_cmd_status)

    ingest = subparsers.add_parser("ingest", help="download immutable raw NSE archives")
    ingest.add_argument("--start", required=True, help="first date to ingest (YYYY-MM-DD)")
    ingest.add_argument("--end", required=True, help="last date to ingest (YYYY-MM-DD)")
    ingest.add_argument(
        "--rate-limit",
        type=float,
        default=1.0,
        help="minimum seconds between HTTP requests (default: 1.0)",
    )
    ingest.add_argument(
        "--kinds",
        nargs="+",
        default=None,
        help=(
            "archive kinds (default: sec_bhavdata_full udiff_cm legacy_cm "
            "indices corporate_actions)"
        ),
    )
    ingest.add_argument("--raw-dir", help="override the raw archive directory")
    ingest.set_defaults(func=_cmd_ingest)

    etl = subparsers.add_parser("etl", help="build adjusted panel, masks, features and splits")
    etl.add_argument("--config", help="experiment config path")
    etl.set_defaults(func=_cmd_etl)

    mine = subparsers.add_parser("mine", help="Tier 1 vectorized mining into the registry")
    mine.add_argument("--config", help="experiment config path")
    mine.add_argument("--families", nargs="+", default=None, help="strategy families to mine")
    mine.add_argument("--max-trials", type=int, default=50, help="trial budget (default: 50)")
    mine.add_argument("--seed", type=int, default=42, help="sampling seed (default: 42)")
    mine.add_argument("--candidate", help="run a custom candidate .py file instead of the grid")
    mine.add_argument("--name", help="strategy name for a custom candidate (default: file stem)")
    mine.add_argument(
        "--family",
        default="custom",
        help="strategy family label for a custom candidate (default: custom)",
    )
    mine.add_argument(
        "--rebalance",
        choices=("D", "W", "2W", "M"),
        default="W",
        help="rebalance frequency for a custom candidate (default: W)",
    )
    mine.add_argument(
        "--top-n",
        type=int,
        default=15,
        help="portfolio size for a custom candidate (default: 15)",
    )
    mine.add_argument(
        "--weighting",
        choices=("equal", "signal", "inv_vol", "direct"),
        default="equal",
        help=(
            "position weighting for a custom candidate (default: equal); "
            "'direct' treats the signal as the target weight and may hold cash"
        ),
    )
    mine.add_argument(
        "--max-weight",
        type=float,
        default=0.15,
        help="hard per-name weight cap for a custom candidate (default: 0.15)",
    )
    mine.add_argument(
        "--island",
        default="default",
        help="island label recorded with the trial (default: default)",
    )
    mine.add_argument(
        "--agent",
        default="agent",
        help="agent label recorded with the trial (default: agent)",
    )
    mine.add_argument(
        "--min-holding-days",
        type=int,
        default=5,
        help="minimum holding period for a custom candidate (default: 5)",
    )
    mine.add_argument(
        "--rebalance-deadband",
        type=float,
        default=0.0,
        help=(
            "skip rebalances smaller than this weight change for held names "
            "(default: 0.0)"
        ),
    )
    mine.add_argument(
        "--params",
        default="{}",
        help="JSON object of candidate parameters (default: {})",
    )
    mine.add_argument(
        "--hypothesis",
        default="",
        help="economic rationale recorded with the trial",
    )
    mine.add_argument(
        "--no-sandbox",
        action="store_true",
        help="run a custom candidate via AST check + direct import (no bwrap)",
    )
    mine.set_defaults(func=_cmd_mine)

    verify = subparsers.add_parser("verify", help="Tier 2 verification and adversarial gates")
    verify.add_argument("--config", help="experiment config path")
    verify.add_argument("--top-k", type=int, default=3, help="verify the top K Tier 1 trials")
    verify.add_argument(
        "--trial-id",
        action="append",
        default=None,
        help="explicit trial id to verify (repeatable)",
    )
    verify.add_argument(
        "--no-sandbox",
        action="store_true",
        help="re-run custom candidates via direct import instead of bwrap",
    )
    verify.set_defaults(func=_cmd_verify)

    holdout = subparsers.add_parser("holdout", help="one-shot frozen holdout evaluation")
    holdout.add_argument("--config", help="experiment config path")
    holdout.add_argument(
        "--freeze",
        action="store_true",
        help="freeze the experiment, then evaluate the holdout",
    )
    holdout.add_argument(
        "--trial-id",
        action="append",
        default=None,
        help="explicit trial id to evaluate (repeatable; default: verified passes)",
    )
    holdout.add_argument(
        "--cost-profile",
        default="base",
        help="cost profile used for the holdout run (default: base)",
    )
    holdout.add_argument(
        "--no-sandbox",
        action="store_true",
        help="re-run custom candidates via direct import instead of bwrap",
    )
    holdout.set_defaults(func=_cmd_holdout)

    history = subparsers.add_parser(
        "history", help="experiment leaderboard, budget, N_eff/PBO and hypotheses"
    )
    history.add_argument("--config", help="experiment config path")
    history.add_argument("--top", type=int, default=15, help="leaderboard size (default: 15)")
    history.add_argument("--json", action="store_true", help="emit raw JSON")
    history.set_defaults(func=_cmd_history)

    inspect = subparsers.add_parser(
        "inspect", help="full diagnostics for one logged trial"
    )
    inspect.add_argument("--trial-id", required=True, help="logged trial id")
    inspect.add_argument("--config", help="experiment config path")
    inspect.add_argument("--json", action="store_true", help="emit raw JSON")
    inspect.set_defaults(func=_cmd_inspect)

    scaffold = subparsers.add_parser(
        "scaffold-candidate", help="write a causal starter .py candidate"
    )
    scaffold.add_argument("--out", required=True, help="output .py path")
    scaffold.add_argument("--name", help="strategy name placed in the scaffold")
    scaffold.set_defaults(func=_cmd_scaffold_candidate)

    signal_compare = subparsers.add_parser(
        "signal-compare",
        help="read-only holdings/return comparison between a trial and a candidate",
    )
    signal_compare.add_argument("--trial-id", required=True, help="logged trial id (A)")
    signal_compare.add_argument("--candidate", required=True, help="candidate .py path (B)")
    signal_compare.add_argument("--config", help="experiment config path")
    signal_compare.add_argument(
        "--params", help="JSON parameter object for candidate B (default: inherit A)"
    )
    signal_compare.add_argument(
        "--rebalance",
        choices=("D", "W", "2W", "M"),
        default=None,
        help="rebalance frequency override for B (default: inherit A)",
    )
    signal_compare.add_argument(
        "--top-n", type=int, default=None, help="portfolio size override for B"
    )
    signal_compare.add_argument(
        "--weighting",
        choices=("equal", "signal", "inv_vol", "direct"),
        default=None,
        help="weighting override for B",
    )
    signal_compare.add_argument(
        "--max-weight", type=float, default=None, help="per-name cap override for B"
    )
    signal_compare.add_argument(
        "--min-holding-days",
        type=int,
        default=None,
        help="minimum holding period override for B",
    )
    signal_compare.add_argument(
        "--rebalance-deadband",
        type=float,
        default=None,
        help="rebalance deadband override for B",
    )
    signal_compare.add_argument(
        "--no-sandbox",
        action="store_true",
        help="run candidates via direct import instead of bwrap",
    )
    signal_compare.add_argument("--json", action="store_true", help="emit strict JSON")
    signal_compare.set_defaults(func=_cmd_signal_compare)

    dashboard = subparsers.add_parser(
        "dashboard", help="launch the read-only research dashboard"
    )
    dashboard.add_argument("--host", default="127.0.0.1", help="bind address (default: 127.0.0.1)")
    dashboard.add_argument("--port", type=int, default=8765, help="port (default: 8765)")
    dashboard.add_argument("--config", help="experiment config path")
    dashboard.set_defaults(func=_cmd_dashboard)

    from .registry.feedback import FEEDBACK_CATEGORIES, FEEDBACK_SEVERITIES

    feedback = subparsers.add_parser(
        "feedback",
        help="log diagnoses, bugs and feature requests upward to the coordinator",
    )
    feedback.add_argument("--config", help="experiment config path")
    feedback.add_argument("--island", help="island label that produced the feedback")
    feedback.add_argument("--agent", help="agent label that produced the feedback")
    feedback.add_argument("--category", choices=FEEDBACK_CATEGORIES, help="feedback category")
    feedback.add_argument(
        "--severity",
        choices=FEEDBACK_SEVERITIES,
        default="medium",
        help="feedback severity (default: medium)",
    )
    feedback.add_argument("--title", help="one-line summary")
    feedback.add_argument("--detail", help="full diagnosis, reproduction steps or proposal")
    feedback.add_argument("--trial-id", help="optional related trial id")
    feedback.add_argument(
        "--list",
        action="store_true",
        dest="list_mode",
        help="list recorded feedback instead of writing a new record",
    )
    feedback.add_argument("--limit", type=int, default=50, help="max records to list (default: 50)")
    feedback.add_argument("--json", action="store_true", help="emit strict JSON")
    feedback.set_defaults(func=_cmd_feedback)

    kite_test = subparsers.add_parser(
        "kite-test", help="authenticate with Kite and fetch 10 days of NSE:RELIANCE"
    )
    kite_test.set_defaults(func=_cmd_kite_test)

    kite_backfill = subparsers.add_parser(
        "kite-backfill", help="download Zerodha historical daily candles per symbol"
    )
    kite_backfill.add_argument("--start", required=True, help="first date (YYYY-MM-DD)")
    kite_backfill.add_argument("--end", required=True, help="last date (YYYY-MM-DD)")
    kite_backfill.add_argument(
        "--symbols", required=True, help="comma-separated NSE tradingsymbols"
    )
    kite_backfill.add_argument(
        "--interval", default="day", help="Kite interval (default: day)"
    )
    kite_backfill.add_argument("--out-dir", help="override the output directory")
    kite_backfill.set_defaults(func=_cmd_kite_backfill)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    load_dotenv_if_present()
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "command", None):
        parser.print_help()
        return 0
    return args.func(args)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
