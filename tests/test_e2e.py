"""Wave 4 end-to-end tests: mine -> verify -> freeze -> holdout, plus the CLI.

The synthetic dataset is deliberately realistic rather than pretty: 15 liquid
ISINs over 550 business days (400 train + 150 holdout), full monolithic trends,
delivery percentages with holes, a handful of circuit-locked bars and a synthetic
Nifty 50 series. That is enough for every gate to have something to chew on while
staying fast enough for CI.
"""

from __future__ import annotations

import math
import subprocess
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
import pytest

from stratminer.config import load_costs_config
from stratminer.mining import (
    MiningSummary,
    evaluate_holdout,
    run_custom_candidate_file,
    run_mining_sweep,
    save_report_bundle,
    verify_top_candidates,
)
from stratminer.registry import (
    HoldoutAccessError,
    RegistryFrozenError,
    TrialRegistry,
)
from stratminer.sandbox import detect_sandbox_capabilities
from stratminer.types import (
    EQUITY_PANEL_COLUMNS,
    ExperimentConfig,
    StrategySpec,
    UniverseRules,
    VerifyGates,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
TRADING_DAYS = 252
TRAIN_DAYS = 400
HOLDOUT_DAYS = 150

CAPABILITIES = detect_sandbox_capabilities()
requires_bwrap = pytest.mark.skipif(
    not CAPABILITIES["bwrap_usable"],
    reason="bubblewrap is not usable on this host (unprivileged user namespaces disabled)",
)

CUSTOM_STRATEGY_SOURCE = '''
import polars as pl


def generate_signals(panel, params):
    window = int(params.get("window", 10))
    frame = panel.sort(["isin", "trade_date"])
    close = pl.col("adj_close")
    momentum = close / close.shift(window).over("isin") - 1.0
    return frame.select(
        pl.col("trade_date"),
        pl.col("isin"),
        pl.when(momentum > 0.0).then(momentum).otherwise(None).alias("signal"),
    )
'''


# ---------------------------------------------------------------------------
# Synthetic NSE panel + benchmark
# ---------------------------------------------------------------------------


def _business_days(n_days: int, start: date) -> list[date]:
    days: list[date] = []
    cursor = start
    while len(days) < n_days:
        if cursor.weekday() < 5:
            days.append(cursor)
        cursor += timedelta(days=1)
    return days


def _build_equity_panel(dates: list[date], n_stocks: int = 15, seed: int = 2026) -> pl.DataFrame:
    """Full ``EQUITY_PANEL_COLUMNS`` panel with trends, delivery and lock bars."""

    rng = np.random.default_rng(seed)
    n_days = len(dates)
    day_index = np.arange(n_days, dtype=float)

    columns: dict[str, list[Any]] = {name: [] for name in EQUITY_PANEL_COLUMNS}

    for stock in range(n_stocks):
        isin = f"INE{stock:07d}A01"
        symbol = f"STK{stock:02d}"
        start_price = float(rng.uniform(90.0, 420.0))
        drift = float(rng.uniform(0.0002, 0.0010))
        vol = float(rng.uniform(0.010, 0.020))
        cycle_amp = float(rng.uniform(0.0005, 0.0025))
        phase = float(rng.uniform(0.0, 2.0 * math.pi))

        cycle = cycle_amp * np.sin(day_index / 28.0 + phase)
        shocks = rng.normal(0.0, vol, n_days)
        returns = np.clip(drift + cycle + shocks, -0.09, 0.12)
        returns[0] = 0.0
        adj_close = start_price * np.exp(np.cumsum(returns))

        high_u = rng.uniform(0.002, 0.020, n_days)
        low_u = rng.uniform(0.002, 0.020, n_days)
        adj_high = adj_close * (1.0 + high_u)
        adj_low = adj_close * (1.0 - low_u)
        adj_open = adj_close * (1.0 + rng.normal(0.0, 0.004, n_days))

        volume = np.round(np.exp(rng.normal(12.0, 0.5, n_days))).astype(np.int64) + 5_000
        turnover_lacs = adj_close * volume / 1.0e5

        deliv_base = 52.0 + 10.0 * np.sin(day_index / 40.0 + phase)
        deliv_per = np.clip(rng.normal(deliv_base, 10.0), 0.0, 100.0)
        deliv_missing = rng.random(n_days) < 0.05
        spread = 4.0 + np.abs(rng.normal(0.0, 2.0, n_days))

        previous_close = float(adj_close[0])
        for offset, day in enumerate(dates):
            locked = (offset + stock * 3) % 61 == 0
            tradable = (offset + stock * 5) % 43 != 0
            deliv_value = None if deliv_missing[offset] else round(float(deliv_per[offset]), 4)
            columns["trade_date"].append(day)
            columns["isin"].append(isin)
            columns["symbol"].append(symbol)
            columns["series"].append("EQ")
            columns["open"].append(round(float(adj_open[offset]), 4))
            columns["high"].append(round(float(adj_high[offset]), 4))
            columns["low"].append(round(float(adj_low[offset]), 4))
            columns["close"].append(round(float(adj_close[offset]), 4))
            columns["prev_close"].append(round(previous_close, 4))
            columns["volume"].append(int(volume[offset]))
            columns["turnover_lacs"].append(round(float(turnover_lacs[offset]), 4))
            columns["deliv_qty"].append(
                None if deliv_value is None else int(volume[offset] * deliv_value / 100.0)
            )
            columns["deliv_per"].append(deliv_value)
            columns["price_adj_factor"].append(1.0)
            columns["tr_adj_factor"].append(1.0)
            columns["adj_open"].append(round(float(adj_open[offset]), 4))
            columns["adj_high"].append(round(float(adj_high[offset]), 4))
            columns["adj_low"].append(round(float(adj_low[offset]), 4))
            columns["adj_close"].append(round(float(adj_close[offset]), 4))
            columns["ret_1d"].append(
                0.0 if offset == 0 else round(float(adj_close[offset] / previous_close - 1.0), 6)
            )
            columns["eq_mask"].append(True)
            columns["liq_mask"].append(True)
            columns["limit_lock_mask"].append(bool(locked))
            columns["tradable_mask"].append(bool(tradable and not locked))
            columns["adv_20d_inr"].append(None)  # filled below
            columns["vol_20d"].append(None)  # filled below
            columns["spread_proxy_bps"].append(round(float(spread[offset]), 4))
            previous_close = float(adj_close[offset])

    panel = pl.DataFrame(columns).with_columns(
        pl.col("trade_date").cast(pl.Date),
        pl.col("isin").cast(pl.Utf8),
        pl.col("symbol").cast(pl.Utf8),
        pl.col("series").cast(pl.Utf8),
    )
    panel = panel.with_columns(
        (pl.col("turnover_lacs") * 1.0e5).alias("_turnover_inr"),
    )
    panel = panel.with_columns(
        pl.col("_turnover_inr")
        .rolling_mean(window_size=20, min_samples=1)
        .over("isin")
        .alias("adv_20d_inr"),
        (
            pl.col("ret_1d").rolling_std(window_size=20, min_samples=5).over("isin")
            * math.sqrt(TRADING_DAYS)
        ).alias("vol_20d"),
    )
    return panel.drop("_turnover_inr").select(list(EQUITY_PANEL_COLUMNS))


def _build_indices(dates: list[date], seed: int = 99) -> pl.DataFrame:
    rng = np.random.default_rng(seed)
    n_days = len(dates)
    returns = rng.normal(0.0003, 0.008, n_days)
    returns[0] = 0.0
    close = 18_000.0 * np.exp(np.cumsum(returns))
    frame = pl.DataFrame(
        {
            "trade_date": dates,
            "index_name": ["Nifty 50"] * n_days,
            "open": close * 0.999,
            "high": close * 1.004,
            "low": close * 0.996,
            "close": close,
            "volume": [1_000_000.0] * n_days,
            "turnover_cr": [25_000.0] * n_days,
            "pe": [22.0] * n_days,
            "pb": [4.0] * n_days,
            "div_yield": [1.2] * n_days,
        }
    )
    return frame.with_columns(pl.col("trade_date").cast(pl.Date))


def _build_dataset() -> tuple[pl.DataFrame, pl.DataFrame, pl.DataFrame, list[date]]:
    all_dates = _business_days(TRAIN_DAYS + HOLDOUT_DAYS, date(2020, 1, 1))
    panel = _build_equity_panel(all_dates)
    indices = _build_indices(all_dates)
    train_dates = all_dates[:TRAIN_DAYS]
    holdout_dates = all_dates[TRAIN_DAYS:]
    train_panel = panel.filter(pl.col("trade_date").is_in(train_dates))
    holdout_panel = panel.filter(pl.col("trade_date").is_in(holdout_dates))
    return train_panel, holdout_panel, indices, holdout_dates


def _experiment_config() -> ExperimentConfig:
    all_dates = _business_days(TRAIN_DAYS + HOLDOUT_DAYS, date(2020, 1, 1))
    train_dates = all_dates[:TRAIN_DAYS]
    holdout_dates = all_dates[TRAIN_DAYS:]
    return ExperimentConfig(
        experiment_id="exp_e2e_wave4",
        train_start=train_dates[0],
        train_end=train_dates[-1],
        holdout_start=holdout_dates[0],
        holdout_end=holdout_dates[-1],
        universe=UniverseRules(
            series="EQ",
            min_median_turnover_lacs=0.0,
            top_k_liquid=15,
            rebalance_universe_freq="M",
        ),
        initial_capital_inr=1_000_000.0,
        mining_cost_profile="mining_light",
        verify_cost_profiles=["gross", "statutory", "base", "stress"],
        verify_gates=VerifyGates(
            min_dsr=0.0,
            max_pbo=1.0,
            trim_top_pct=0.05,
            min_trimmed_sharpe=-10.0,
            require_causality_pass=True,
            min_trades=0,
        ),
    )


def _custom_signal_fn(panel: pl.DataFrame, params: dict[str, Any]) -> pl.DataFrame:
    """In-process twin of the sandboxed candidate (used for Tier 2 drift)."""

    window = int(params.get("window", 10))
    frame = panel.sort(["isin", "trade_date"])
    close = pl.col("adj_close")
    momentum = close / close.shift(window).over("isin") - 1.0
    return frame.select(
        pl.col("trade_date"),
        pl.col("isin"),
        pl.when(momentum > 0.0).then(momentum).otherwise(None).alias("signal"),
    )


# ---------------------------------------------------------------------------
# Test 1 — full lifecycle
# ---------------------------------------------------------------------------


@requires_bwrap
def test_full_mining_verification_holdout_lifecycle(tmp_path: Path) -> None:
    train_panel, holdout_panel, indices, _ = _build_dataset()
    experiment = _experiment_config()
    costs = load_costs_config()
    registry_dir = tmp_path / "registry"
    reports_dir = tmp_path / "reports"

    assert train_panel.height == TRAIN_DAYS * 15
    assert holdout_panel.height == HOLDOUT_DAYS * 15

    with TrialRegistry(registry_dir) as registry:
        # -- Tier 1 -------------------------------------------------------
        summary = run_mining_sweep(
            train_panel, experiment, costs, registry, max_trials=12
        )
        assert isinstance(summary, MiningSummary)
        assert summary.experiment_id == experiment.experiment_id
        assert summary.n_trials_logged == 12
        assert summary.n_eff is not None and summary.n_eff >= 1.0
        assert summary.pbo is not None and 0.0 <= summary.pbo <= 1.0
        assert summary.top_trials
        assert (
            summary.top_trials[0]["sharpe"] >= summary.top_trials[-1]["sharpe"]
        )
        for entry in summary.top_trials:
            assert {
                "trial_id",
                "strategy_name",
                "family",
                "sharpe",
                "cagr",
                "max_drawdown",
                "annual_turnover",
                "dsr",
            } <= set(entry)
            assert entry["dsr"] is not None

        # -- custom candidate in the real sandbox -------------------------
        candidate_path = tmp_path / "custom_strategy.py"
        candidate_path.write_text(CUSTOM_STRATEGY_SOURCE, encoding="utf-8")
        train_parquet = tmp_path / "train_panel.parquet"
        train_panel.write_parquet(train_parquet)

        custom_spec = StrategySpec(
            name="custom_momentum_10d",
            family="custom",
            params={"window": 10},
            rebalance_freq="W",
            top_n=10,
            min_holding_days=5,
        )
        custom_result = run_custom_candidate_file(
            candidate_path,
            train_parquet,
            custom_spec,
            experiment,
            costs,
            registry,
            use_sandbox=True,
        )
        assert custom_result.tier == "tier1_vectorized"
        assert len(custom_result.daily_returns) == len(custom_result.daily_dates)
        assert custom_result.metadata.get("sandbox_backend")

        trials_after_custom = registry.list_trials(
            experiment.experiment_id, tier="tier1_vectorized"
        )
        assert len(trials_after_custom) == 13
        assert custom_result.trial_id in {t["trial_id"] for t in trials_after_custom}

        # -- Tier 2 verification ------------------------------------------
        custom_fns = {
            "custom": _custom_signal_fn,
            custom_result.trial_id: _custom_signal_fn,
        }
        benchmark = indices.filter(pl.col("index_name") == "Nifty 50").sort("trade_date")
        train_benchmark = benchmark.filter(
            pl.col("trade_date").is_in(train_panel["trade_date"].unique().to_list())
        )
        benchmark_dates = train_benchmark["trade_date"].to_list()
        benchmark_closes = train_benchmark["close"].to_list()

        reports = verify_top_candidates(
            train_panel,
            experiment,
            costs,
            registry,
            top_k=2,
            benchmark_dates=benchmark_dates,
            benchmark_closes=benchmark_closes,
            custom_signal_fns=custom_fns,
        )
        assert len(reports) == 2
        for report in reports:
            assert report.causality_passed is True
            assert report.dsr is not None
            assert report.n_eff is not None
            assert report.pbo is not None
            assert set(report.cost_regime_metrics) >= {
                "gross",
                "statutory",
                "base",
                "stress",
            }
            assert report.trimmed_metrics is not None
            assert set(report.delay_metrics) == {"next_open", "next_close", "t2_open"}
            assert "years" in report.regime_breakdown
            assert report.gates

        logged = registry.list_verifications(experiment.experiment_id)
        assert len(logged) == 2
        assert all(entry["report"]["trial_id"] == report.trial_id for entry, report in zip(
            logged, reports, strict=True
        ))

        # -- report bundle ------------------------------------------------
        bundle = save_report_bundle(
            reports_dir,
            experiment.experiment_id,
            mining_summary=summary,
            verification_reports=reports,
        )
        assert bundle.is_dir()
        assert (bundle / "mining_summary.md").is_file()
        assert (bundle / "mining_summary.json").is_file()
        verification_md = list(bundle.glob("verification_*.md"))
        verification_json = list(bundle.glob("verification_*.json"))
        assert len(verification_md) == 2
        assert len(verification_json) == 2
        text = "\n".join(path.read_text(encoding="utf-8") for path in verification_md)
        for needle in ("Cost Sensitivity", "Top-5%", "DSR", "Gate"):
            assert needle in text

        # -- holdout guard before freeze -----------------------------------
        top_trial_id = summary.top_trials[0]["trial_id"]
        with pytest.raises(HoldoutAccessError):
            evaluate_holdout(
                holdout_panel,
                experiment,
                costs,
                registry,
                trial_ids=[top_trial_id],
                freeze_now=False,
            )

        # -- freeze + one-shot holdout -------------------------------------
        holdout_results = evaluate_holdout(
            holdout_panel,
            experiment,
            costs,
            registry,
            trial_ids=[top_trial_id],
            freeze_now=True,
        )
        assert registry.is_frozen(experiment.experiment_id)
        assert len(holdout_results) == 1
        assert holdout_results[0].tier == "tier2_event"
        assert holdout_results[0].trial_id == top_trial_id
        assert len(holdout_results[0].daily_returns) == len(
            holdout_results[0].daily_dates
        )
        assert registry.list_holdout_runs(experiment.experiment_id)

        holdout_bundle = save_report_bundle(
            reports_dir,
            experiment.experiment_id,
            verification_reports=reports,
            holdout_results=holdout_results,
        )
        comparison = (holdout_bundle / "holdout_comparison.md").read_text(encoding="utf-8")
        assert "Holdout Comparison" in comparison
        assert "IS Sharpe" in comparison and "OOS Sharpe" in comparison
        assert top_trial_id in comparison
        assert (holdout_bundle / "holdout_results.json").is_file()

        # -- post-freeze guardrails ----------------------------------------
        with pytest.raises(RegistryFrozenError):
            run_mining_sweep(train_panel, experiment, costs, registry, max_trials=2)
        with pytest.raises(HoldoutAccessError):
            evaluate_holdout(
                holdout_panel,
                experiment,
                costs,
                registry,
                trial_ids=[top_trial_id],
            )


# ---------------------------------------------------------------------------
# Test 2 — CLI smoke tests
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "args",
    [
        ["--help"],
        ["status"],
        ["mine", "--help"],
        ["verify", "--help"],
        ["holdout", "--help"],
    ],
)
def test_cli_smoke(args: list[str]) -> None:
    completed = subprocess.run(
        ["uv", "run", "stratminer", *args],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    assert "stratminer" in (completed.stdout + completed.stderr).lower()
