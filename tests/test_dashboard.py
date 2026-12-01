"""Wave 6B tests: the read-only localhost dashboard API and HTTP server.

The fixture builds a real (tiny) research project — SQLite registry, return
series in both the per-trial and legacy layouts, candidate sources, a
verification report, a research log and an island heartbeat — then serves it on
an ephemeral loopback port exactly as the CLI would.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx
import polars as pl
import pytest

from stratminer.dashboard import create_server
from stratminer.registry import TrialRegistry, append_feedback
from stratminer.types import (
    BacktestResult,
    ExperimentConfig,
    GateCheckResult,
    PerformanceMetrics,
    StrategySpec,
    UniverseRules,
    VerificationReport,
    VerifyGates,
)

EXPERIMENT_ID = "exp_dashboard_test"
ALPHA = "t1-alpha-momentum"
BETA = "t1-beta-value"
GAMMA = "t1-gamma-reversion"

GATE_NAMES = (
    "causality_perturbation",
    "trim_top_trades",
    "execution_delay",
    "parameter_stability",
    "dsr",
    "pbo",
    "base_cost_sharpe",
    "min_trades",
)

CANDIDATE_SOURCE = '''"""Synthetic momentum candidate used by the dashboard tests."""

import polars as pl


def generate_signals(panel, params):
    window = int(params.get("lookback", 40))
    close = pl.col("adj_close")
    momentum = close / close.shift(window).over("isin") - 1.0
    return panel.select(
        pl.col("trade_date"),
        pl.col("isin"),
        pl.when(momentum > 0.0).then(momentum).otherwise(None).alias("signal"),
    )
'''


# ---------------------------------------------------------------------------
# Builders
# ---------------------------------------------------------------------------


def _metrics(
    sharpe: float,
    *,
    cagr: float = 0.18,
    max_drawdown: float = -0.12,
    turnover: float = 4.5,
    num_trades: int = 120,
    profit_factor: float = 1.5,
    win_rate: float = 0.56,
) -> PerformanceMetrics:
    return PerformanceMetrics(
        cagr=cagr,
        ann_vol=0.14,
        sharpe=sharpe,
        sortino=sharpe * 1.3,
        calmar=cagr / abs(max_drawdown) if max_drawdown else 0.0,
        max_drawdown=max_drawdown,
        max_dd_duration_days=180,
        annual_turnover=turnover,
        avg_holding_days=21.0,
        win_rate=win_rate,
        profit_factor=profit_factor,
        payoff_ratio=1.2,
        exposure=0.7,
        num_trades=num_trades,
        total_return=cagr * 3.0,
    )


def _gate(name: str, passed: bool, summary: str, details: dict | None = None) -> GateCheckResult:
    return GateCheckResult(
        name=name,
        passed=passed,
        status="PASS" if passed else "FAIL",
        summary=summary,
        details=details or {},
    )


def _gates(*, all_pass: bool) -> list[GateCheckResult]:
    gates = []
    for name in GATE_NAMES:
        passed = True if all_pass else name not in {"trim_top_trades", "dsr"}
        gates.append(
            _gate(
                name,
                passed,
                f"{name} {'passed' if passed else 'failed'} in the synthetic fixture",
                {"synthetic": True, "name": name},
            )
        )
    return gates


def _trial(
    *,
    trial_id: str,
    strategy: StrategySpec,
    island: str,
    agent: str,
    hypothesis: str,
    sharpe: float,
    start: date,
    n_days: int,
    metadata: dict | None = None,
) -> BacktestResult:
    dates = [start + timedelta(days=offset) for offset in range(n_days)]
    returns = [0.0008 + ((offset % 9) - 4) * 0.0007 for offset in range(n_days)]
    payload = {
        "island": island,
        "agent": agent,
        "hypothesis": hypothesis,
    }
    payload.update(metadata or {})
    return BacktestResult(
        trial_id=trial_id,
        strategy=strategy,
        tier="tier1_vectorized",
        cost_profile="mining_light",
        fill_mode="next_open",
        start_date=dates[0],
        end_date=dates[-1],
        metrics=_metrics(sharpe, num_trades=n_days * 2),
        daily_dates=dates,
        daily_returns=returns,
        metadata=payload,
    )


def _experiment_config() -> ExperimentConfig:
    return ExperimentConfig(
        experiment_id=EXPERIMENT_ID,
        train_start=date(2020, 1, 1),
        train_end=date(2023, 12, 31),
        holdout_start=date(2024, 1, 1),
        holdout_end=date(2026, 11, 30),
        universe=UniverseRules(min_median_turnover_lacs=100.0, top_k_liquid=300),
        initial_capital_inr=1_000_000.0,
        mining_cost_profile="mining_light",
        verify_cost_profiles=["gross", "statutory", "base", "stress"],
        verify_gates=VerifyGates(
            min_dsr=0.5,
            max_pbo=0.5,
            trim_top_pct=0.05,
            min_trimmed_sharpe=0.5,
            min_trades=30,
        ),
    )


def _regime_breakdown() -> dict:
    return {
        "years": {
            "2021": {
                "cagr": 0.26,
                "sharpe": 1.8,
                "max_drawdown": -0.09,
                "total_return": 0.26,
                "n_days": 252.0,
            },
            "2022": {
                "cagr": -0.04,
                "sharpe": -0.2,
                "max_drawdown": -0.21,
                "total_return": -0.04,
                "n_days": 248.0,
            },
        },
        "regimes": {
            "bull": {
                "cagr": 0.31,
                "sharpe": 1.9,
                "max_drawdown": -0.1,
                "total_return": 0.31,
                "n_days": 300.0,
            },
            "bear_sideways": {
                "cagr": -0.08,
                "sharpe": -0.4,
                "max_drawdown": -0.19,
                "total_return": -0.08,
                "n_days": 200.0,
            },
        },
        "benchmark_available": True,
    }


def _verification(
    trial_id: str,
    strategy: StrategySpec,
    *,
    passed: bool,
    base_sharpe: float,
    trimmed_sharpe: float,
    dsr: float,
    n_eff: float,
    pbo: float,
) -> VerificationReport:
    return VerificationReport(
        trial_id=trial_id,
        strategy=strategy,
        overall_passed=passed,
        dsr=dsr,
        n_eff=n_eff,
        pbo=pbo,
        causality_passed=True,
        cost_regime_metrics={
            "gross": _metrics(base_sharpe + 0.4),
            "statutory": _metrics(base_sharpe + 0.2),
            "base": _metrics(base_sharpe),
            "stress": _metrics(base_sharpe - 0.35),
        },
        trimmed_metrics=_metrics(trimmed_sharpe),
        delay_metrics={
            "next_open": _metrics(base_sharpe),
            "next_close": _metrics(base_sharpe + 0.05),
            "t2_open": _metrics(base_sharpe + 0.1),
        },
        regime_breakdown=_regime_breakdown(),
        gates=_gates(all_pass=passed),
    )


def _write_candidate(root: Path, name: str) -> Path:
    path = root / "registry" / "candidates" / f"{name}.py"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(CANDIDATE_SOURCE, encoding="utf-8")
    return path


def _build_project(root: Path) -> Path:
    registry = TrialRegistry(root / "registry")

    momentum = StrategySpec(
        name="mt_momentum_delivery",
        family="momentum",
        params={"lookback": 120, "w_mom": 0.5, "w_lowvol": 0.2},
        rebalance_freq="2W",
        top_n=15,
        weighting="inv_vol",
    )
    value = StrategySpec(
        name="value_quality_blend",
        family="value",
        params={"book_to_price": 0.4, "roe": 0.3},
        rebalance_freq="M",
        top_n=20,
        weighting="equal",
    )
    reversion = StrategySpec(
        name="short_term_reversion",
        family="mean_reversion",
        params={"lookback": 5, "zscore_entry": 2.0},
        rebalance_freq="W",
        top_n=12,
        weighting="signal",
    )

    alpha_candidate = _write_candidate(root, ALPHA)
    _write_candidate(root, BETA)

    alpha = _trial(
        trial_id=ALPHA,
        strategy=momentum,
        island="portfolio_opt",
        agent="momentum_agent",
        hypothesis=(
            "Winners near 52-week highs with rising delivery accumulation keep "
            "outperforming after delivery costs."
        ),
        sharpe=1.4,
        start=date(2021, 1, 1),
        n_days=300,
        metadata={
            "candidate_path": str(alpha_candidate),
            "candidate_source_name": "alpha_candidate.py",
            "max_corr_with_existing": 0.42,
            "most_similar_trial_id": "t1-prior-0001",
        },
    )
    beta = _trial(
        trial_id=BETA,
        strategy=value,
        island="portfolio_opt",
        agent="value_agent",
        hypothesis="Cheap high-ROE compounders mean-revert upward over one month.",
        sharpe=0.9,
        start=date(2021, 1, 1),
        n_days=120,
        metadata={
            "max_corr_with_existing": 0.91,
            "most_similar_trial_id": ALPHA,
        },
    )
    gamma = _trial(
        trial_id=GAMMA,
        strategy=reversion,
        island="mean_reversion",
        agent="statarb_agent",
        hypothesis="Five-day oversold bounces persist in liquid large caps.",
        sharpe=1.1,
        start=date(2021, 6, 1),
        n_days=160,
    )

    registry.register_experiment(_experiment_config())
    for trial in (alpha, beta, gamma):
        registry.log_trial(EXPERIMENT_ID, trial)

    registry.log_verification(
        EXPERIMENT_ID,
        _verification(
            ALPHA,
            momentum,
            passed=True,
            base_sharpe=1.1,
            trimmed_sharpe=0.72,
            dsr=0.82,
            n_eff=2.4,
            pbo=0.18,
        ),
    )
    registry.log_verification(
        EXPERIMENT_ID,
        _verification(
            BETA,
            value,
            passed=False,
            base_sharpe=0.4,
            trimmed_sharpe=-0.2,
            dsr=0.3,
            n_eff=2.1,
            pbo=0.42,
        ),
    )
    registry.close()

    # Per-trial return parquet files (new layout): alpha without a trial_id
    # column (the file stem is the id), gamma as written by the registry with a
    # trial_id column. Beta is migrated to the legacy monolithic file only, so
    # both storage layouts are exercised.
    returns_dir = root / "registry" / "returns" / EXPERIMENT_ID
    returns_dir.mkdir(parents=True, exist_ok=True)
    for trial in (alpha, gamma):
        pl.DataFrame(
            {
                "trade_date": pl.Series(trial.daily_dates, dtype=pl.Date),
                "daily_return": trial.daily_returns,
            }
        ).write_parquet(returns_dir / f"{trial.trial_id}.parquet")

    beta_returns = returns_dir / f"{BETA}.parquet"
    if beta_returns.exists():
        beta_returns.unlink()
    pl.DataFrame(
        {
            "trial_id": [BETA] * len(beta.daily_returns),
            "trade_date": pl.Series(beta.daily_dates, dtype=pl.Date),
            "daily_return": beta.daily_returns,
            "tier": ["tier1_vectorized"] * len(beta.daily_returns),
        }
    ).write_parquet(root / "registry" / f"returns_{EXPERIMENT_ID}.parquet")

    # Research log: mined events plus one verification event. Beta's
    # verification is only in SQLite, exercising the merge/dedupe path.
    log_dir = root / "reports" / EXPERIMENT_ID
    log_dir.mkdir(parents=True, exist_ok=True)
    entries = [
        {
            "timestamp": "2026-11-30T20:15:48+00:00",
            "event": "mine_candidate",
            "trial_id": ALPHA,
            "strategy_name": momentum.name,
            "family": momentum.family,
            "island": "portfolio_opt",
            "agent": "momentum_agent",
            "hypothesis": alpha.metadata["hypothesis"],
            "sharpe": 1.4,
            "cagr": 0.24,
        },
        {
            "timestamp": "2026-11-30T20:18:02+00:00",
            "event": "mine_candidate",
            "trial_id": BETA,
            "strategy_name": value.name,
            "family": value.family,
            "island": "portfolio_opt",
            "agent": "value_agent",
            "hypothesis": beta.metadata["hypothesis"],
            "sharpe": 0.9,
            "cagr": 0.17,
        },
        {
            "timestamp": "2026-11-30T20:20:12+00:00",
            "event": "verify",
            "trial_id": ALPHA,
            "strategy_name": momentum.name,
            "family": momentum.family,
            "island": "portfolio_opt",
            "agent": "momentum_agent",
            "overall_passed": True,
            "base_sharpe": 1.1,
            "trimmed_sharpe": 0.72,
            "causality_passed": True,
            "failed_gates": [],
        },
        {
            "timestamp": "2026-11-30T20:21:44+00:00",
            "event": "mine_candidate",
            "trial_id": GAMMA,
            "strategy_name": reversion.name,
            "family": reversion.family,
            "island": "mean_reversion",
            "agent": "statarb_agent",
            "hypothesis": gamma.metadata["hypothesis"],
            "sharpe": 1.1,
            "cagr": 0.2,
        },
    ]
    (log_dir / "research_log.jsonl").write_text(
        "\n".join(json.dumps(entry) for entry in entries) + "\n", encoding="utf-8"
    )

    # One fresh heartbeat, one stale one, so live/idle states are both covered.
    islands_dir = root / "registry" / "islands"
    islands_dir.mkdir(parents=True, exist_ok=True)
    (islands_dir / "momentum_agent.json").write_text(
        json.dumps(
            {
                "island": "portfolio_opt",
                "agent": "momentum_agent",
                "status": "mining",
                "step": "trial 4/10",
                "current_action": "scoring delivery-accumulation candidates",
                "updated_at": datetime.now(UTC).isoformat(),
            }
        ),
        encoding="utf-8",
    )
    (islands_dir / "statarb_agent.json").write_text(
        json.dumps(
            {
                "island": "mean_reversion",
                "agent": "statarb_agent",
                "status": "mining",
                "step": "trial 2/10",
                "current_action": "waiting on a slot",
                "updated_at": (datetime.now(UTC) - timedelta(hours=2)).isoformat(),
            }
        ),
        encoding="utf-8",
    )

    append_feedback(
        root,
        experiment_id=EXPERIMENT_ID,
        island="portfolio_opt",
        agent="momentum_agent",
        category="gate_diagnosis",
        severity="high",
        title="Trim gate understates diversified Sharpe",
        detail="A 100-name book loses most of its Sharpe after trimming 5% of trades.",
        trial_id=ALPHA,
    )
    append_feedback(
        root,
        experiment_id=EXPERIMENT_ID,
        island="mean_reversion",
        agent="statarb_agent",
        category="feature_request",
        severity="low",
        title="Add sector-neutral weighting",
        detail="Please support sector-neutral portfolio construction in Tier 1.",
    )
    return root


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def project_root(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return _build_project(tmp_path_factory.mktemp("dashboard_project"))


@contextmanager
def _running_server(root: Path) -> Iterator[str]:
    server = create_server("127.0.0.1", 0, project_root=root)
    thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
    )
    thread.start()
    host, port = server.server_address[:2]
    try:
        yield f"http://{host}:{port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


@pytest.fixture(scope="module")
def base_url(project_root: Path) -> Iterator[str]:
    with _running_server(project_root) as url:
        yield url


@pytest.fixture(scope="module")
def client(base_url: str) -> Iterator[httpx.Client]:
    with httpx.Client(base_url=base_url, timeout=10.0) as http:
        yield http


def _get(client: httpx.Client, path: str) -> httpx.Response:
    response = client.get(path)
    assert response.status_code == 200, response.text
    return response


# ---------------------------------------------------------------------------
# HTTP surface
# ---------------------------------------------------------------------------


def test_root_serves_dashboard_html(client: httpx.Client) -> None:
    response = _get(client, "/")
    assert "text/html" in response.headers["content-type"]
    body = response.text
    assert "stratminer" in body
    assert "/api/overview" in body
    assert "Equity curves" in body
    assert response.headers["cache-control"] == "no-store"


def test_health_endpoint(client: httpx.Client) -> None:
    assert _get(client, "/api/health").json() == {"ok": True}


def test_overview_counts_islands_and_agents(client: httpx.Client) -> None:
    overview = _get(client, "/api/overview").json()

    assert overview["experiment_id"] == EXPERIMENT_ID
    assert overview["frozen"] is False
    assert overview["n_trials"] == 3
    assert overview["n_verified"] == 2
    assert overview["n_verified_passed"] == 1
    assert overview["n_holdout_runs"] == 0
    assert overview["best_tier1_sharpe"] == pytest.approx(1.4)
    assert overview["best_verified_base_sharpe"] == pytest.approx(1.1)
    assert overview["n_eff"] == pytest.approx(2.1)
    assert overview["pbo"] == pytest.approx(0.42)
    assert overview["updated_at_utc"]

    islands = {island["island"]: island for island in overview["islands"]}
    assert set(islands) == {"portfolio_opt", "mean_reversion"}

    portfolio = islands["portfolio_opt"]
    assert portfolio["n_trials"] == 2
    assert portfolio["n_verified"] == 2
    assert portfolio["n_passed"] == 1
    assert portfolio["best_sharpe"] == pytest.approx(1.4)
    assert {agent["agent"] for agent in portfolio["agents"]} == {
        "momentum_agent",
        "value_agent",
    }

    momentum = next(agent for agent in portfolio["agents"] if agent["agent"] == "momentum_agent")
    assert momentum["n_trials"] == 1
    assert momentum["n_verified"] == 1
    assert momentum["n_passed"] == 1
    assert momentum["latest_trial_id"] == ALPHA
    assert momentum["latest_strategy"] == "mt_momentum_delivery"
    assert "52-week" in momentum["latest_hypothesis"]
    assert momentum["live_status"] == "mining"

    reversion = islands["mean_reversion"]
    assert reversion["n_trials"] == 1
    assert reversion["n_verified"] == 0
    statarb = reversion["agents"][0]
    assert statarb["agent"] == "statarb_agent"
    assert statarb["live_status"] == "idle"


def test_trials_filter_by_island_and_agent(client: httpx.Client) -> None:
    all_trials = _get(client, "/api/trials").json()
    assert {trial["trial_id"] for trial in all_trials} == {ALPHA, BETA, GAMMA}

    portfolio = _get(client, "/api/trials?island=portfolio_opt").json()
    assert {trial["trial_id"] for trial in portfolio} == {ALPHA, BETA}
    assert all(trial["island"] == "portfolio_opt" for trial in portfolio)

    momentum = _get(client, "/api/trials?island=portfolio_opt&agent=momentum_agent").json()
    assert [trial["trial_id"] for trial in momentum] == [ALPHA]
    assert momentum[0]["overall_passed"] is True
    assert momentum[0]["gates_total"] == len(GATE_NAMES)
    assert momentum[0]["trimmed_sharpe"] == pytest.approx(0.72)

    clone = next(trial for trial in portfolio if trial["trial_id"] == BETA)
    assert clone["max_corr_with_existing"] == pytest.approx(0.91)
    assert clone["is_clone_warning"] is True
    assert clone["overall_passed"] is False


def test_trial_detail_has_curve_gates_and_source(client: httpx.Client) -> None:
    detail = _get(client, f"/api/trial/{ALPHA}").json()

    assert detail["trial_id"] == ALPHA
    assert detail["strategy"]["name"] == "mt_momentum_delivery"
    assert detail["tier1_metrics"]["sharpe"] == pytest.approx(1.4)
    assert "52-week" in detail["hypothesis"]
    assert detail["max_corr_with_existing"] == pytest.approx(0.42)
    assert detail["most_similar_trial_id"] == "t1-prior-0001"

    curve = detail["equity_curve"]
    assert curve, "equity curve should not be empty"
    assert len(curve) <= 200
    assert curve[0]["date"] == "2021-01-01"
    assert all({"date", "equity", "drawdown"} <= set(point) for point in curve)
    assert curve[0]["equity"] == pytest.approx(0.998, rel=1e-6)
    assert curve[0]["drawdown"] == pytest.approx(-0.002, rel=1e-6)
    assert curve[-1]["equity"] > 0

    verification = detail["verification"]
    assert verification is not None
    assert verification["overall_passed"] is True
    assert verification["dsr"] == pytest.approx(0.82)
    assert set(verification["cost_regime_metrics"]) == {
        "gross",
        "statutory",
        "base",
        "stress",
    }
    assert verification["trimmed_metrics"]["sharpe"] == pytest.approx(0.72)
    assert {"next_open", "next_close", "t2_open"} <= set(verification["delay_metrics"])
    assert verification["regime_breakdown"]["years"]["2021"]["sharpe"] == pytest.approx(1.8)
    assert {gate["name"] for gate in verification["gates"]} == set(GATE_NAMES)
    assert all("status" in gate and "summary" in gate for gate in verification["gates"])

    source = detail["candidate_source"]
    assert source is not None
    assert "def generate_signals" in source
    assert detail["candidate_path"].endswith(f"{ALPHA}.py")


def test_trial_detail_falls_back_to_candidate_directory(client: httpx.Client) -> None:
    detail = _get(client, f"/api/trial/{BETA}").json()
    assert detail["candidate_source"] is not None
    assert "def generate_signals" in detail["candidate_source"]
    # Beta has no per-trial parquet file: its curve must come from the legacy
    # monolithic returns_<experiment>.parquet written by the registry.
    assert detail["equity_curve"]
    assert detail["equity_curve"][0]["date"] == "2021-01-01"

    missing = client.get("/api/trial/does-not-exist")
    assert missing.status_code == 404
    assert missing.json()["status"] == 404


def test_equity_curves_and_activity_feed(client: httpx.Client) -> None:
    curves = _get(client, "/api/curves?limit=8").json()
    assert len(curves) >= 2
    for curve in curves:
        assert {"trial_id", "strategy_name", "island", "sharpe", "points"} <= set(curve)
        assert curve["points"]
        assert all({"date", "equity"} <= set(point) for point in curve["points"])
        assert curve["total_return"] == pytest.approx(curve["points"][-1]["equity"] - 1.0, abs=1e-5)

    reversion = _get(client, "/api/curves?island=mean_reversion").json()
    assert reversion
    assert all(curve["island"] == "mean_reversion" for curve in reversion)

    feed = _get(client, "/api/feed?limit=40").json()
    assert isinstance(feed, list) and feed
    kinds = {event["kind"] for event in feed}
    assert "MINED" in kinds
    assert "VERIFIED PASS" in kinds
    assert "VERIFIED FAIL" in kinds  # beta exists only in SQLite
    assert "HEARTBEAT" in kinds
    for event in feed:
        assert {"kind", "timestamp", "message", "island", "agent"} <= set(event)

    # Verification events are deduped against the research log.
    alpha_verifies = [
        event
        for event in feed
        if event["trial_id"] == ALPHA and event["kind"].startswith("VERIFIED")
    ]
    assert len(alpha_verifies) == 1
    alpha_mined = [
        event for event in feed if event["trial_id"] == ALPHA and event["kind"] == "MINED"
    ]
    assert len(alpha_mined) == 1

    only_reversion = _get(client, "/api/feed?island=mean_reversion").json()
    assert only_reversion
    assert all(event["island"] == "mean_reversion" for event in only_reversion)


def test_feedback_endpoint_and_filters(client: httpx.Client) -> None:
    feedback = _get(client, "/api/feedback").json()
    assert isinstance(feedback, list)
    assert len(feedback) == 2
    for item in feedback:
        assert {
            "feedback_id",
            "timestamp",
            "island",
            "agent",
            "category",
            "severity",
            "title",
            "detail",
            "status",
        } <= set(item)

    portfolio = _get(client, "/api/feedback?island=portfolio_opt").json()
    assert len(portfolio) == 1
    assert portfolio[0]["agent"] == "momentum_agent"
    assert portfolio[0]["severity"] == "high"
    assert portfolio[0]["trial_id"] == ALPHA

    momentum = _get(client, "/api/feedback?agent=momentum_agent").json()
    assert [item["feedback_id"] for item in momentum] == [portfolio[0]["feedback_id"]]

    combined = _get(
        client, "/api/feedback?island=mean_reversion&agent=statarb_agent"
    ).json()
    assert len(combined) == 1
    assert combined[0]["category"] == "feature_request"

    assert len(_get(client, "/api/feedback?limit=1").json()) == 1
    assert _get(client, "/api/feedback?island=missing").json() == []


def test_feedback_events_in_activity_feed(client: httpx.Client) -> None:
    feed = _get(client, "/api/feed?limit=80").json()
    feedback_events = [event for event in feed if event["kind"] == "feedback"]
    assert len(feedback_events) == 2
    titles = {event["message"] for event in feedback_events}
    assert "Trim gate understates diversified Sharpe" in titles
    assert "Add sector-neutral weighting" in titles
    for event in feedback_events:
        assert {"island", "agent", "timestamp"} <= set(event)

    reversion = _get(client, "/api/feed?island=mean_reversion&limit=80").json()
    reversion_feedback = [event for event in reversion if event["kind"] == "feedback"]
    assert len(reversion_feedback) == 1
    assert reversion_feedback[0]["agent"] == "statarb_agent"


def test_unknown_api_endpoint_returns_404(client: httpx.Client) -> None:
    response = client.get("/api/nope")
    assert response.status_code == 404
    assert response.json()["error"]


def test_empty_project_is_safe(tmp_path: Path) -> None:
    empty_root = tmp_path / "empty_project"
    empty_root.mkdir()

    with _running_server(empty_root) as url:
        with httpx.Client(base_url=url, timeout=10.0) as http:
            assert http.get("/").status_code == 200
            overview = http.get("/api/overview")
            assert overview.status_code == 200
            payload = overview.json()
            assert payload["n_trials"] == 0
            assert payload["n_verified"] == 0
            assert payload["islands"] == []
            assert payload["best_tier1_sharpe"] is None

            assert http.get("/api/trials").json() == []
            assert http.get("/api/curves").json() == []
            assert http.get("/api/feed").json() == []
            assert http.get("/api/feedback").json() == []
            assert http.get("/api/trial/none").status_code == 404
