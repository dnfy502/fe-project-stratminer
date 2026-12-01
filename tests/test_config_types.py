"""Wave 1 contract tests: config loading, JSON round-trips, and CLI wiring."""

from __future__ import annotations

import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

from stratminer import (
    BacktestResult,
    CostsConfig,
    ExperimentConfig,
    PerformanceMetrics,
    StrategySpec,
)
from stratminer.config import (
    get_data_dirs,
    get_project_root,
    load_costs_config,
    load_experiment_config,
)
from stratminer.types import EQUITY_PANEL_COLUMNS

ROOT = Path(__file__).resolve().parents[1]


# ---------------------------------------------------------------------------
# Config loading
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def costs() -> CostsConfig:
    return load_costs_config()


@pytest.fixture(scope="module")
def experiment() -> ExperimentConfig:
    return load_experiment_config()


def test_costs_config_loads_and_matches_2026_schedule(costs: CostsConfig) -> None:
    assert set(costs.profiles) == {"gross", "mining_light", "statutory", "base", "stress"}

    delivery = costs.delivery
    assert delivery.stt_buy_pct == pytest.approx(0.001)
    assert delivery.stt_sell_pct == pytest.approx(0.001)
    assert delivery.nse_txn_pct == pytest.approx(0.0000297)
    assert delivery.ipft_pct == pytest.approx(0.000001)
    assert delivery.sebi_pct == pytest.approx(0.000001)
    assert delivery.stamp_buy_pct == pytest.approx(0.00015)
    assert delivery.gst_pct == pytest.approx(0.18)
    assert delivery.dp_charge_per_scrip_inr == pytest.approx(15.34)
    assert delivery.brokerage_pct == 0.0

    intraday = costs.intraday
    assert intraday.brokerage_pct == pytest.approx(0.0003)
    assert intraday.brokerage_cap_inr == pytest.approx(20.0)
    assert intraday.stt_buy_pct == 0.0
    assert intraday.stt_sell_pct == pytest.approx(0.00025)
    assert intraday.stamp_buy_pct == pytest.approx(0.00003)
    assert intraday.dp_charge_per_scrip_inr == 0.0


def test_cost_profiles_have_expected_regimes(costs: CostsConfig) -> None:
    gross = costs.get_profile("gross")
    assert gross.fee_model == "zero"
    assert gross.slippage_mult == 0.0

    mining = costs.get_profile("mining_light")
    assert mining.fee_model == "flat"
    assert mining.flat_fee_bps == 15.0
    assert mining.include_dp is False
    assert mining.slippage_mult == 0.0

    statutory = costs.get_profile("statutory")
    assert statutory.fee_model == "statutory"
    assert statutory.include_dp is True
    assert statutory.slippage_mult == 0.0

    base = costs.get_profile("base")
    assert base.include_dp is True
    assert base.slippage_mult == 1.0
    assert base.impact_y == 0.5
    assert base.min_half_spread_bps_large == 5.0
    assert base.min_half_spread_bps_mid == 12.0
    assert base.max_adv_participation == 0.02

    stress = costs.get_profile("stress")
    assert stress.slippage_mult == 2.0
    assert stress.impact_y == 1.0
    assert stress.min_half_spread_bps_large == 10.0
    assert stress.min_half_spread_bps_mid == 25.0
    assert stress.max_adv_participation == 0.02


def test_experiment_config_loads(experiment: ExperimentConfig) -> None:
    assert experiment.experiment_id == "exp_01_nse_medium_term"
    assert experiment.train_start == date(2020, 1, 1)
    assert experiment.train_end == date(2023, 12, 31)
    assert experiment.holdout_start == date(2024, 1, 1)
    assert experiment.holdout_end == date(2026, 11, 30)

    universe = experiment.universe
    assert universe.series == "EQ"
    assert universe.min_median_turnover_lacs == 100.0
    assert universe.top_k_liquid == 300
    assert universe.rebalance_universe_freq == "M"

    assert experiment.initial_capital_inr == 1_000_000.0
    assert experiment.mining_cost_profile == "mining_light"
    assert experiment.verify_cost_profiles == ["gross", "statutory", "base", "stress"]

    gates = experiment.verify_gates
    assert gates.min_dsr == 0.95
    assert gates.max_pbo == 0.30
    assert gates.trim_top_pct == 0.05
    assert gates.min_trimmed_sharpe == 0.5
    assert gates.require_causality_pass is True
    assert gates.min_trades == 30


def test_config_files_live_under_configs() -> None:
    assert (ROOT / "configs" / "india_costs_2026.yaml").is_file()
    assert (ROOT / "configs" / "experiment_01.yaml").is_file()
    assert get_project_root() == ROOT


def test_data_dirs_are_rooted_at_project() -> None:
    dirs = get_data_dirs()
    assert dirs["raw"] == ROOT / "data" / "raw"
    assert dirs["curated"] == ROOT / "data" / "curated"
    assert dirs["splits"] == ROOT / "data" / "splits"
    assert dirs["registry"] == ROOT / "registry"
    assert dirs["reports"] == ROOT / "reports"


# ---------------------------------------------------------------------------
# JSON round-trips
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("loader,model_type", [
    (load_costs_config, CostsConfig),
    (load_experiment_config, ExperimentConfig),
])
def test_config_json_round_trip(loader, model_type) -> None:
    original = loader()
    payload = original.model_dump_json()
    restored = model_type.model_validate_json(payload)
    assert restored == original
    assert restored.model_dump(mode="json") == original.model_dump(mode="json")


def _metrics() -> PerformanceMetrics:
    return PerformanceMetrics(
        cagr=0.18,
        ann_vol=0.22,
        sharpe=0.82,
        sortino=1.1,
        calmar=0.9,
        max_drawdown=-0.2,
        max_dd_duration_days=120,
        annual_turnover=2.5,
        avg_holding_days=21.0,
        win_rate=0.54,
        profit_factor=1.35,
        payoff_ratio=1.15,
        exposure=0.85,
        num_trades=42,
        total_return=0.65,
    )


def test_backtest_result_json_round_trip() -> None:
    result = BacktestResult(
        trial_id="trial-0001",
        strategy=StrategySpec(name="mom_12_1", family="momentum", params={"lookback": 252}),
        tier="tier2_event",
        cost_profile="base",
        fill_mode="next_open",
        start_date=date(2020, 1, 1),
        end_date=date(2023, 12, 31),
        metrics=_metrics(),
        daily_dates=[date(2020, 1, 2), date(2020, 1, 3)],
        daily_returns=[0.001, -0.002],
        metadata={"universe": "nse_top300"},
    )
    restored = BacktestResult.model_validate_json(result.model_dump_json())
    assert restored == result
    assert restored.daily_dates[0] == date(2020, 1, 2)
    assert restored.strategy.params["lookback"] == 252


def test_panel_schema_is_stable() -> None:
    assert len(EQUITY_PANEL_COLUMNS) == len(set(EQUITY_PANEL_COLUMNS))
    assert EQUITY_PANEL_COLUMNS[0] == "trade_date"
    for column in ("isin", "adj_close", "tradable_mask", "adv_20d_inr", "spread_proxy_bps"):
        assert column in EQUITY_PANEL_COLUMNS


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _cli_command() -> list[str]:
    exe = shutil.which("stratminer")
    if exe:
        return [exe]
    return [sys.executable, "-m", "stratminer.cli"]


@pytest.mark.parametrize("args", [["--help"], ["ingest", "--help"], ["verify", "--help"]])
def test_cli_help_exits_cleanly(args: list[str]) -> None:
    proc = subprocess.run(_cli_command() + args, capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, proc.stderr
    assert "usage: stratminer" in proc.stdout


def test_cli_bare_invocation_prints_help() -> None:
    proc = subprocess.run(_cli_command(), capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0
    assert "usage: stratminer" in proc.stdout
