"""Command-line entrypoint for stratminer.

The CLI is a thin shell over the library: every subcommand validates config,
loads the *physical* split it is allowed to see, calls one orchestrator
function, and prints a compact Rich summary. Heavy imports (numba, sklearn,
sandbox) happen lazily so ``stratminer --help`` stays instant.
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from collections.abc import Sequence
from datetime import date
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
    load_experiment_config,
)
from .types import ExperimentConfig, StrategySpec, VerificationReport

COMMANDS = ("status", "ingest", "etl", "mine", "verify", "holdout")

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
    for column in ("#", "Trial", "Strategy", "Family", "Sharpe", "CAGR", "MaxDD", "DSR"):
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
            spec = StrategySpec(
                name=candidate.stem or "custom_candidate",
                family="custom",
                params={},
                rebalance_freq="W",
                top_n=15,
                min_holding_days=5,
            )
            result = run_custom_candidate_file(
                candidate,
                _split_panel_path(dirs["splits"], "train", experiment),
                spec,
                experiment,
                costs,
                registry,
                use_sandbox=not args.no_sandbox,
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
    holdout.set_defaults(func=_cmd_holdout)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "command", None):
        parser.print_help()
        return 0
    return args.func(args)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
