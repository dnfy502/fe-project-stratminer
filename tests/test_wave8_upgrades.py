"""Wave 8: warmup-aware evaluation, anti-gaming gates and agent tools."""

from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path

import httpx
import numpy as np
import polars as pl
import pytest

from stratminer.backtest import (
    apply_rebalance_deadband,
    compute_metrics,
    run_event_backtest,
    run_vectorized_backtest,
)
from stratminer.config import load_costs_config, load_experiment_config
from stratminer.dashboard import create_server
from stratminer.ingest.etl import (
    build_splits,
    write_curated_indices,
    write_curated_panel,
)
from stratminer.mining.runner import compare_signals
from stratminer.registry import TrialRegistry
from stratminer.stats import deduplicate_trial_matrix
from stratminer.types import (
    BacktestResult,
    ExperimentConfig,
    StrategySpec,
    UniverseRules,
    VerifyGates,
)
from stratminer.verify import run_verification_suite

# ---------------------------------------------------------------------------
# Synthetic panel helpers
# ---------------------------------------------------------------------------


@pytest.fixture()
def costs():
    return load_costs_config()


def _business_days(n_days: int, start: date = date(2021, 1, 4)) -> list[date]:
    days: list[date] = []
    cursor = start
    while len(days) < n_days:
        if cursor.weekday() < 5:
            days.append(cursor)
        cursor += timedelta(days=1)
    return days


def _random_paths(
    n_isins: int, n_days: int, *, seed: int = 7
) -> dict[str, list[tuple[float, float]]]:
    rng = np.random.default_rng(seed)
    paths: dict[str, list[tuple[float, float]]] = {}
    for k in range(n_isins):
        daily = rng.normal(0.0005 + 0.0002 * k, 0.011, n_days)
        close = 100.0 * np.cumprod(1.0 + daily)
        open_px = np.empty(n_days)
        open_px[0] = close[0]
        open_px[1:] = close[:-1] * 1.0005
        paths[f"INE{k:03d}"] = list(zip(open_px.tolist(), close.tolist(), strict=True))
    return paths


def _panel_from_paths(
    paths: dict[str, list[tuple[float, float]]], dates: list[date]
) -> pl.DataFrame:
    rows: list[dict[str, object]] = []
    for isin, series in paths.items():
        for i, day in enumerate(dates):
            open_px, close_px = series[i]
            rows.append(
                {
                    "trade_date": day,
                    "isin": isin,
                    "symbol": isin,
                    "open": float(open_px),
                    "high": float(max(open_px, close_px)),
                    "low": float(min(open_px, close_px)),
                    "close": float(close_px),
                    "adj_open": float(open_px),
                    "adj_close": float(close_px),
                    "ret_1d": 0.0,
                    "tradable_mask": True,
                    "limit_lock_mask": False,
                    "vol_20d": 0.012,
                    "spread_proxy_bps": 10.0,
                    "adv_20d_inr": 1.0e10,
                }
            )
    return pl.DataFrame(rows).sort(["trade_date", "isin"])


def _panel_signals(dates: list[date], isins: list[str], score_fn) -> pl.DataFrame:
    rows = [
        {"trade_date": day, "isin": isin, "signal": float(score_fn(i, k))}
        for i, day in enumerate(dates)
        for k, isin in enumerate(isins)
    ]
    return pl.DataFrame(rows)


def _gates(**overrides) -> VerifyGates:
    values = {
        "min_dsr": 0.0,
        "max_pbo": 1.0,
        "trim_top_pct": 0.05,
        "min_trimmed_sharpe": -10.0,
        "require_causality_pass": True,
        "min_trades": 0,
    }
    values.update(overrides)
    return VerifyGates(**values)


def _experiment_config(
    *,
    train_start: date = date(2021, 1, 4),
    train_end: date = date(2023, 12, 29),
    holdout_start: date = date(2024, 1, 1),
    holdout_end: date = date(2024, 12, 31),
    gates: VerifyGates | None = None,
    warmup_calendar_days: int = 0,
) -> ExperimentConfig:
    return ExperimentConfig(
        experiment_id="exp_wave8_test",
        train_start=train_start,
        train_end=train_end,
        holdout_start=holdout_start,
        holdout_end=holdout_end,
        warmup_calendar_days=warmup_calendar_days,
        universe=UniverseRules(
            series="EQ",
            min_median_turnover_lacs=0.0,
            top_k_liquid=50,
            rebalance_universe_freq="M",
        ),
        initial_capital_inr=1_000_000.0,
        mining_cost_profile="mining_light",
        verify_cost_profiles=["gross", "statutory", "base", "stress"],
        verify_gates=gates or _gates(),
    )


def _pad_panel(panel: pl.DataFrame) -> pl.DataFrame:
    from stratminer.types import EQUITY_PANEL_COLUMNS

    columns: dict[str, object] = {}
    for column in EQUITY_PANEL_COLUMNS:
        if column in panel.columns:
            columns[column] = panel[column]
        elif column in {"isin", "symbol", "series"}:
            columns[column] = ["INE001A01001"] * panel.height
        elif column.endswith("_mask"):
            columns[column] = [True] * panel.height
        else:
            columns[column] = [1.0] * panel.height
    return pl.DataFrame(columns).select(list(EQUITY_PANEL_COLUMNS))


# ---------------------------------------------------------------------------
# 1. Warmup-aware splits
# ---------------------------------------------------------------------------


def test_warmup_splits_keep_firewall_and_include_history(tmp_path: Path) -> None:
    dates = [date(2019, 12, 20) + timedelta(days=i) for i in range(22)]
    panel = pl.DataFrame({"trade_date": dates, "isin": ["INE001A01001"] * len(dates)})
    curated = tmp_path / "curated"
    write_curated_panel(_pad_panel(panel), curated)
    indices = pl.DataFrame(
        {
            "trade_date": dates,
            "index_name": ["Nifty 50"] * len(dates),
            "close": [100.0 + i for i in range(len(dates))],
        }
    )
    write_curated_indices(indices, curated)

    config = _experiment_config(
        train_start=date(2020, 1, 1),
        train_end=date(2020, 1, 5),
        holdout_start=date(2020, 1, 6),
        holdout_end=date(2020, 1, 10),
        warmup_calendar_days=10,
    )
    summary = build_splits(curated, tmp_path / "splits", config)

    train_dir = tmp_path / "splits" / "train_2020-01-01_2020-01-05"
    holdout_dir = tmp_path / "splits" / "holdout_2020-01-06_2020-01-10"
    train = pl.read_parquet(train_dir / "equity_daily.parquet")
    holdout = pl.read_parquet(holdout_dir / "equity_daily.parquet")

    assert train["trade_date"].min() == date(2019, 12, 22)
    assert train["trade_date"].max() == date(2020, 1, 5)
    assert holdout["trade_date"].min() == date(2019, 12, 27)
    assert holdout["trade_date"].max() == date(2020, 1, 10)
    # The strict firewall is measured against holdout_start, not the padded min.
    assert train["trade_date"].max() < config.holdout_start
    assert summary["train_max"] == "2020-01-05"

    train_indices = pl.read_parquet(train_dir / "indices_daily.parquet")
    holdout_indices = pl.read_parquet(holdout_dir / "indices_daily.parquet")
    assert train_indices["trade_date"].min() == date(2019, 12, 22)
    assert holdout_indices["trade_date"].min() == date(2019, 12, 27)


def test_warmup_splits_reject_train_crossing_holdout_start(tmp_path: Path) -> None:
    dates = [date(2019, 12, 20) + timedelta(days=i) for i in range(22)]
    panel = pl.DataFrame({"trade_date": dates, "isin": ["INE001A01001"] * len(dates)})
    curated = tmp_path / "curated"
    write_curated_panel(_pad_panel(panel), curated)
    config = _experiment_config(
        train_start=date(2020, 1, 1),
        train_end=date(2020, 1, 6),
        holdout_start=date(2020, 1, 6),
        holdout_end=date(2020, 1, 10),
        warmup_calendar_days=10,
    )
    with pytest.raises(ValueError, match="overlap"):
        build_splits(curated, tmp_path / "splits", config)


# ---------------------------------------------------------------------------
# 2. eval_start_date in both engines
# ---------------------------------------------------------------------------


def test_eval_start_returns_both_engines_after_warmup(costs) -> None:
    dates = _business_days(300)
    isins = [f"INE{k:03d}" for k in range(5)]
    panel = _panel_from_paths(_random_paths(5, 300), dates)
    rng = np.random.default_rng(11)
    scores = np.cumsum(rng.normal(0.0, 1.0, (len(dates), 5)), axis=0)
    signals = _panel_signals(dates, isins, lambda i, k: scores[i, k])
    strategy = StrategySpec(
        name="warm_rotation",
        family="test",
        rebalance_freq="W",
        top_n=3,
        weighting="equal",
        max_weight=0.5,
        min_holding_days=0,
    )
    eval_start = dates[150]

    tier1 = run_vectorized_backtest(
        panel,
        signals,
        strategy,
        costs,
        cost_profile="statutory",
        initial_capital_inr=1e8,
        trial_id="t1-warm",
        eval_start_date=eval_start,
    )
    tier2 = run_event_backtest(
        panel,
        signals,
        strategy,
        costs,
        cost_profile="statutory",
        initial_capital_inr=1e8,
        t1_settlement=False,
        trial_id="t2-warm",
        eval_start_date=eval_start,
    )

    for result in (tier1, tier2):
        assert result.start_date >= eval_start
        assert all(when >= eval_start for when in result.daily_dates)
        assert len(result.daily_dates) == len(result.daily_returns)
    assert all(trade.entry_date >= eval_start for trade in tier2.trades)
    assert abs(tier1.metrics.cagr - tier2.metrics.cagr) * 1e4 < 5.0
    assert abs(tier1.metrics.total_return - tier2.metrics.total_return) * 1e4 < 5.0
    assert tier1.metrics.exposure == pytest.approx(tier2.metrics.exposure, abs=0.02)


def test_eval_start_at_first_date_is_unchanged(costs) -> None:
    dates = _business_days(120)
    panel = _panel_from_paths(_random_paths(3, 120), dates)
    isins = [f"INE{k:03d}" for k in range(3)]
    signals = _panel_signals(dates, isins, lambda i, k: float((i + k) % 7))
    strategy = StrategySpec(
        name="unchanged",
        family="test",
        rebalance_freq="W",
        top_n=2,
        weighting="equal",
        max_weight=0.6,
        min_holding_days=0,
    )

    baseline = run_vectorized_backtest(
        panel, signals, strategy, costs, cost_profile="gross"
    )
    explicit = run_vectorized_backtest(
        panel,
        signals,
        strategy,
        costs,
        cost_profile="gross",
        eval_start_date=dates[0],
    )
    assert explicit.daily_dates == baseline.daily_dates
    assert explicit.daily_returns == baseline.daily_returns
    assert explicit.metrics == baseline.metrics


# ---------------------------------------------------------------------------
# 3. Anti-gaming gates
# ---------------------------------------------------------------------------


def _fake_runner(daily_dates: list[date], daily_returns: list[float], exposure: float):
    def runner(panel: pl.DataFrame, strategy: StrategySpec, profile: str, fill_mode: str):
        metrics = compute_metrics(
            daily_dates, daily_returns, exposure=exposure, trades=None
        )
        return BacktestResult(
            trial_id="trial_1",
            strategy=strategy,
            tier="tier1_vectorized",
            cost_profile=profile,  # type: ignore[arg-type]
            fill_mode=fill_mode,  # type: ignore[arg-type]
            start_date=daily_dates[0],
            end_date=daily_dates[-1],
            metrics=metrics,
            daily_dates=list(daily_dates),
            daily_returns=list(daily_returns),
            trades=[],
        )

    return runner


def _causal_panel(n_days: int = 80) -> pl.DataFrame:
    dates = [date(2024, 1, 1) + timedelta(days=i) for i in range(n_days)]
    rows = [
        {
            "trade_date": day,
            "isin": "INE001",
            "symbol": "SYM",
            "open": 100.0 + i * 0.1,
            "high": 101.0 + i * 0.1,
            "low": 99.0 + i * 0.1,
            "close": 100.0 + i * 0.1,
            "adj_close": 100.0 + i * 0.1,
            "ret_1d": 0.001,
            "volume": 1000,
        }
        for i, day in enumerate(dates)
    ]
    return pl.DataFrame(rows)


def _causal_signal(panel: pl.DataFrame, params: dict) -> pl.DataFrame:
    window = int(params.get("window", 5))
    return panel.sort(["isin", "trade_date"]).select(
        pl.col("trade_date"),
        pl.col("isin"),
        pl.col("close").rolling_mean(window).over("isin").alias("signal"),
    )


def _gate(report, name: str):
    return next(gate for gate in report.gates if gate.name == name)


def test_min_exposure_gate_rejects_sleeper_and_passes_invested_book() -> None:
    dates = _business_days(100)
    sleeper = [0.0 if i % 10 < 6 else 0.003 for i in range(100)]
    invested = [0.0015 for _ in range(100)]
    strategy = StrategySpec(name="sleeper", family="trend", params={"window": 5})
    panel = _causal_panel()
    config = _experiment_config(gates=_gates(min_exposure=0.55))

    sleeper_report = run_verification_suite(
        "trial_1",
        strategy,
        _causal_signal,
        panel,
        _fake_runner(dates, sleeper, exposure=0.40),
        config,
    )
    invested_report = run_verification_suite(
        "trial_1",
        strategy,
        _causal_signal,
        panel,
        _fake_runner(dates, invested, exposure=0.75),
        config,
    )

    sleeper_gate = _gate(sleeper_report, "min_exposure")
    invested_gate = _gate(invested_report, "min_exposure")
    assert sleeper_gate.passed is False
    assert sleeper_gate.details["active_days_frac"] < 0.55
    assert invested_gate.passed is True
    assert invested_gate.details["active_days_frac"] == pytest.approx(1.0)


def _multi_year_dates() -> list[date]:
    days: list[date] = []
    for year in (2021, 2022, 2023):
        days.extend([date(year, 1, 1) + timedelta(days=i) for i in range(100)])
    return days


def test_temporal_stability_gate_rejects_single_year_burst() -> None:
    dates = _multi_year_dates()
    burst = [0.005 if when.year == 2021 else 0.0 for when in dates]
    steady = [0.0006 for _ in dates]
    strategy = StrategySpec(name="burst", family="trend", params={"window": 5})
    panel = _causal_panel()
    config = _experiment_config(
        gates=_gates(
            max_single_year_pnl_share=0.65, min_positive_years_frac=0.75
        )
    )

    burst_report = run_verification_suite(
        "trial_1",
        strategy,
        _causal_signal,
        panel,
        _fake_runner(dates, burst, exposure=0.8),
        config,
    )
    steady_report = run_verification_suite(
        "trial_1",
        strategy,
        _causal_signal,
        panel,
        _fake_runner(dates, steady, exposure=0.8),
        config,
    )

    burst_gate = _gate(burst_report, "temporal_stability")
    steady_gate = _gate(steady_report, "temporal_stability")
    assert burst_gate.passed is False
    assert burst_gate.details["max_year_share"] > 0.65
    assert burst_gate.details["pos_years_frac"] == pytest.approx(1.0 / 3.0)
    assert steady_gate.passed is True
    assert steady_gate.details["pos_years_frac"] == pytest.approx(1.0)
    assert steady_gate.details["n_valid_years"] == 3


def test_deduplicate_trial_matrix_and_pbo_dedup_mode() -> None:
    rng = np.random.default_rng(3)
    base = rng.normal(0.0005, 0.01, size=(200, 4))
    matrix = np.column_stack([base[:, 0], base[:, 0], base[:, 1], base[:, 2]])
    reduced, kept = deduplicate_trial_matrix(matrix, corr_threshold=0.9)
    assert reduced.shape[1] == len(kept)
    assert len(kept) == 3
    assert not (0 in kept and 1 in kept)

    identical = np.column_stack([base[:, 0]] * 4)
    reduced_all, kept_all = deduplicate_trial_matrix(identical, corr_threshold=0.9)
    assert reduced_all.shape[1] == 2
    assert len(kept_all) == 2

    dates = _business_days(200)
    strategy = StrategySpec(name="dedup", family="trend", params={"window": 5})
    panel = _causal_panel()
    config = _experiment_config(
        gates=_gates(pbo_mode="dedup", pbo_dedup_corr=0.9, max_pbo=0.95)
    )
    report = run_verification_suite(
        "trial_1",
        strategy,
        _causal_signal,
        panel,
        _fake_runner(dates, [0.0008] * 200, exposure=0.8),
        config,
        trial_returns_matrix=matrix,
    )
    pbo_gate = _gate(report, "pbo")
    assert pbo_gate.details["pbo_mode"] == "dedup"
    assert "pbo_experiment" in pbo_gate.details
    assert "pbo_dedup" in pbo_gate.details
    assert pbo_gate.details["n_dedup_clusters"] == 3
    assert report.pbo == pytest.approx(pbo_gate.details["pbo_dedup"])


# ---------------------------------------------------------------------------
# 4. Rebalance deadband
# ---------------------------------------------------------------------------


def test_deadband_skips_micro_rebalances_but_not_exits_or_entries() -> None:
    current = np.array([0.10, 0.10, 0.0, 0.0])
    target = np.array([0.11, 0.0, 0.12, 0.0])
    adjusted = apply_rebalance_deadband(target, current, 0.05)
    assert adjusted[0] == pytest.approx(0.10)  # micro trim suppressed
    assert adjusted[1] == pytest.approx(0.0)  # full exit executes
    assert adjusted[2] == pytest.approx(0.12)  # new entry executes
    assert adjusted[3] == 0.0


def test_deadband_engines_reduce_churn_and_keep_full_exits(costs) -> None:
    dates = _business_days(120)
    panel = _panel_from_paths(_random_paths(2, 120), dates)
    rows = []
    for i, day in enumerate(dates):
        # Stock 0 wobbles by a few bps every week; stock 1 fully exits mid-sample.
        rows.append(
            {
                "trade_date": day,
                "isin": "INE000",
                "signal": 0.50 + (0.01 if i % 10 == 0 else 0.0),
            }
        )
        rows.append(
            {
                "trade_date": day,
                "isin": "INE001",
                "signal": 0.50 if i < 60 else 0.0,
            }
        )
    signals = pl.DataFrame(rows)

    base_spec = StrategySpec(
        name="deadband",
        family="test",
        rebalance_freq="W",
        top_n=2,
        weighting="direct",
        max_weight=1.0,
        min_holding_days=0,
    )
    deadband_spec = base_spec.model_copy(update={"rebalance_deadband": 0.10})

    tier1_base = run_vectorized_backtest(
        panel, signals, base_spec, costs, cost_profile="gross", initial_capital_inr=1e8
    )
    tier1_band = run_vectorized_backtest(
        panel,
        signals,
        deadband_spec,
        costs,
        cost_profile="gross",
        initial_capital_inr=1e8,
    )
    tier2_base = run_event_backtest(
        panel,
        signals,
        base_spec,
        costs,
        cost_profile="gross",
        initial_capital_inr=1e8,
        t1_settlement=False,
    )
    tier2_band = run_event_backtest(
        panel,
        signals,
        deadband_spec,
        costs,
        cost_profile="gross",
        initial_capital_inr=1e8,
        t1_settlement=False,
    )

    assert float(tier1_band.metadata["total_turnover"]) < float(
        tier1_base.metadata["total_turnover"]
    )
    assert len(tier2_band.trades) < len(tier2_base.trades)
    assert any(trade.isin == "INE001" for trade in tier2_band.trades)


# ---------------------------------------------------------------------------
# 5. signal-compare
# ---------------------------------------------------------------------------

_MOMENTUM_SOURCE = '''"""Momentum candidate for signal-compare tests."""

import polars as pl


def generate_signals(panel, params):
    window = int(params.get("lookback", 20))
    close = pl.col("adj_close")
    score = close / close.shift(window).over("isin") - 1.0
    return panel.select(
        pl.col("trade_date"),
        pl.col("isin"),
        score.alias("signal"),
    )
'''

_REVERSAL_SOURCE = '''"""Deliberately different candidate for signal-compare tests."""

import polars as pl


def generate_signals(panel, params):
    window = int(params.get("lookback", 20))
    close = pl.col("adj_close")
    score = -(close / close.shift(window).over("isin") - 1.0)
    return panel.select(
        pl.col("trade_date"),
        pl.col("isin"),
        score.alias("signal"),
    )
'''


def _write_candidate(path: Path, source: str) -> Path:
    path.write_text(source, encoding="utf-8")
    return path


def test_signal_compare_identical_vs_different_candidate(
    costs, tmp_path: Path
) -> None:
    dates = _business_days(160)
    isins = [f"INE{k:03d}" for k in range(6)]
    panel = _panel_from_paths(_random_paths(6, 160), dates)
    experiment = _experiment_config(
        train_start=dates[0],
        train_end=dates[-1],
        holdout_start=dates[-1] + timedelta(days=1),
        holdout_end=dates[-1] + timedelta(days=40),
    )
    candidate = _write_candidate(tmp_path / "cand.py", _MOMENTUM_SOURCE)
    different = _write_candidate(tmp_path / "other.py", _REVERSAL_SOURCE)

    spec = StrategySpec(
        name="compare_a",
        family="custom",
        params={"lookback": 20},
        rebalance_freq="W",
        top_n=3,
        weighting="equal",
        max_weight=0.5,
        min_holding_days=0,
    )
    signals = pl.DataFrame(
        [
            {
                "trade_date": day,
                "isin": isin,
                "signal": float((i + k) % 5),
            }
            for i, day in enumerate(dates)
            for k, isin in enumerate(isins)
        ]
    )
    registry = TrialRegistry(tmp_path / "registry")
    try:
        registry.register_experiment(experiment)
        result = run_vectorized_backtest(
            panel, signals, spec, costs, cost_profile="gross", trial_id="trial-a"
        )
        result.metadata["candidate_path"] = str(candidate)
        registry.log_trial(experiment.experiment_id, result)
        before = len(registry.list_trials(experiment.experiment_id))

        same = compare_signals(
            "trial-a",
            candidate,
            panel,
            experiment,
            costs,
            registry,
            params={"lookback": 20},
            use_sandbox=False,
        )
        other = compare_signals(
            "trial-a",
            different,
            panel,
            experiment,
            costs,
            registry,
            params={"lookback": 20},
            use_sandbox=False,
        )
        after = len(registry.list_trials(experiment.experiment_id))
    finally:
        registry.close()

    assert after == before
    assert same["holding_jaccard"] > 0.99
    assert same["daily_return_corr"] > 0.99
    assert same["mean_abs_weight_diff"] == pytest.approx(0.0, abs=1e-9)
    assert other["holding_jaccard"] < same["holding_jaccard"]
    assert other["daily_return_corr"] < same["daily_return_corr"]


# ---------------------------------------------------------------------------
# 6. Dashboard multi-experiment switcher
# ---------------------------------------------------------------------------


def _dashboard_trial(
    trial_id: str, experiment_id: str, exposure: float
) -> BacktestResult:
    dates = [date(2021, 1, 1) + timedelta(days=i) for i in range(80)]
    returns = [0.0005 + (i % 5) * 0.0001 for i in range(80)]
    strategy = StrategySpec(name=trial_id, family="test", top_n=2)
    metrics = compute_metrics(dates, returns, exposure=exposure)
    return BacktestResult(
        trial_id=trial_id,
        strategy=strategy,
        tier="tier1_vectorized",
        cost_profile="mining_light",
        fill_mode="next_open",
        start_date=dates[0],
        end_date=dates[-1],
        metrics=metrics,
        daily_dates=dates,
        daily_returns=returns,
        metadata={"island": "test", "agent": "agent"},
    )


@contextmanager
def _serve(root: Path, experiment_id: str) -> Iterator[str]:
    server = create_server("127.0.0.1", 0, project_root=root, experiment_id=experiment_id)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        host, port = server.server_address[:2]
        yield f"http://{host}:{port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_dashboard_experiment_switcher_and_exposure(tmp_path: Path) -> None:
    registry = TrialRegistry(tmp_path / "registry")
    exp_one = _experiment_config().model_copy(update={"experiment_id": "exp_one"})
    exp_two = _experiment_config().model_copy(update={"experiment_id": "exp_two"})
    try:
        registry.register_experiment(exp_one)
        registry.register_experiment(exp_two)
        registry.log_trial("exp_one", _dashboard_trial("trial-one", "exp_one", 0.62))
        registry.log_trial("exp_two", _dashboard_trial("trial-two", "exp_two", 0.81))
    finally:
        registry.close()

    with _serve(tmp_path, "exp_one") as base:
        experiments = httpx.get(base + "/api/experiments", timeout=10.0).json()
        assert {entry["experiment_id"] for entry in experiments} == {"exp_one", "exp_two"}

        trials_one = httpx.get(base + "/api/trials", timeout=10.0).json()
        trials_two = httpx.get(
            base + "/api/trials?experiment=exp_two", timeout=10.0
        ).json()
        overview_two = httpx.get(
            base + "/api/overview?experiment=exp_two", timeout=10.0
        ).json()
        missing = httpx.get(
            base + "/api/trial/trial-one?experiment=exp_two", timeout=10.0
        )
        present = httpx.get(
            base + "/api/trial/trial-one?experiment=exp_one", timeout=10.0
        )

        assert [entry["trial_id"] for entry in trials_one] == ["trial-one"]
        assert [entry["trial_id"] for entry in trials_two] == ["trial-two"]
        assert trials_two[0]["exposure"] == pytest.approx(0.81)
        assert overview_two["experiment_id"] == "exp_two"
        assert missing.status_code == 404
        assert present.status_code == 200

        html = httpx.get(base + "/", timeout=10.0).text
        assert "experiment-select" in html
        assert "Exp" in html


# ---------------------------------------------------------------------------
# 7. Pre-registered experiment 2 loads
# ---------------------------------------------------------------------------


def test_experiment_02_config_is_valid() -> None:
    config = load_experiment_config(
        Path(__file__).resolve().parents[1] / "configs" / "experiment_02.yaml"
    )
    assert config.experiment_id == "exp_02_nse_strict"
    assert config.warmup_calendar_days == 365
    assert config.verify_gates.pbo_mode == "dedup"
    assert config.verify_gates.min_exposure == pytest.approx(0.55)
    assert config.verify_gates.max_single_year_pnl_share == pytest.approx(0.65)
    assert config.verify_gates.min_positive_years_frac == pytest.approx(0.75)
