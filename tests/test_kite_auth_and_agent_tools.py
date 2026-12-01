"""Wave 5 tests: Kite TOTP auto-auth and the one-step agent candidate workflow.

Everything here uses synthetic credentials and mocked HTTP transports. No real
``.env`` file, password, TOTP key, API secret or access token is ever read,
printed or asserted against a live service.
"""

from __future__ import annotations

import json
import math
import os
import stat
import subprocess
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import polars as pl
import pytest

from stratminer.config import load_costs_config
from stratminer.ingest import (
    authenticate_kite,
    compute_totp,
    is_kite_auto_login_configured,
    is_kite_configured,
    ist_trading_date,
)
from stratminer.mining import (
    evaluate_holdout,
    get_research_history,
    inspect_trial,
    run_custom_candidate_file,
    verify_top_candidates,
)
from stratminer.registry import TrialRegistry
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
TRAIN_DAYS = 240
HOLDOUT_DAYS = 80

CAPABILITIES = detect_sandbox_capabilities()
requires_bwrap = pytest.mark.skipif(
    not CAPABILITIES["bwrap_usable"],
    reason="bubblewrap is not usable on this host (unprivileged user namespaces disabled)",
)

CANDIDATE_SOURCE = '''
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

TOTP_SECRET = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"  # base32("12345678901234567890")

SYNTHETIC_ENV: dict[str, str] = {
    "KITE_USERNAME": "synthetic-user",
    "KITE_PASSWORD": "synthetic-password",
    "KITE_TOTP_KEY": TOTP_SECRET,
    "KITE_API_KEY": "synthetic-api-key",
    "KITE_API_SECRET": "synthetic-api-secret",
}


# ---------------------------------------------------------------------------
# Synthetic panel
# ---------------------------------------------------------------------------


def _business_days(n_days: int, start: date) -> list[date]:
    days: list[date] = []
    cursor = start
    while len(days) < n_days:
        if cursor.weekday() < 5:
            days.append(cursor)
        cursor += timedelta(days=1)
    return days


def _build_panel(dates: list[date], n_stocks: int = 8, seed: int = 505) -> pl.DataFrame:
    rng = np.random.default_rng(seed)
    n_days = len(dates)
    columns: dict[str, list[Any]] = {name: [] for name in EQUITY_PANEL_COLUMNS}

    for stock in range(n_stocks):
        isin = f"INE{stock:07d}A01"
        symbol = f"AGT{stock:02d}"
        start_price = float(rng.uniform(95.0, 400.0))
        drift = float(rng.uniform(0.0002, 0.0011))
        vol = float(rng.uniform(0.008, 0.018))
        shocks = rng.normal(0.0, vol, n_days)
        returns = np.clip(drift + shocks, -0.09, 0.12)
        returns[0] = 0.0
        adj_close = start_price * np.exp(np.cumsum(returns))
        adj_high = adj_close * (1.0 + rng.uniform(0.002, 0.02, n_days))
        adj_low = adj_close * (1.0 - rng.uniform(0.002, 0.02, n_days))
        adj_open = adj_close * (1.0 + rng.normal(0.0, 0.004, n_days))
        volume = np.round(np.exp(rng.normal(12.0, 0.4, n_days))).astype(np.int64) + 5_000
        turnover_lacs = adj_close * volume / 1.0e5
        deliv_per = np.clip(rng.normal(50.0, 8.0, n_days), 0.0, 100.0)
        spread = 4.0 + np.abs(rng.normal(0.0, 2.0, n_days))
        previous_close = float(adj_close[0])

        for offset, day in enumerate(dates):
            lock = (offset + stock * 3) % 61 == 0
            tradable = (offset + stock * 5) % 43 != 0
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
            columns["deliv_qty"].append(int(volume[offset] * deliv_per[offset] / 100.0))
            columns["deliv_per"].append(round(float(deliv_per[offset]), 4))
            columns["price_adj_factor"].append(1.0)
            columns["tr_adj_factor"].append(1.0)
            columns["adj_open"].append(round(float(adj_open[offset]), 4))
            columns["adj_high"].append(round(float(adj_high[offset]), 4))
            columns["adj_low"].append(round(float(adj_low[offset]), 4))
            columns["adj_close"].append(round(float(adj_close[offset]), 4))
            columns["ret_1d"].append(
                0.0
                if offset == 0
                else round(float(adj_close[offset] / previous_close - 1.0), 6)
            )
            columns["eq_mask"].append(True)
            columns["liq_mask"].append(True)
            columns["limit_lock_mask"].append(bool(lock))
            columns["tradable_mask"].append(bool(tradable and not lock))
            columns["adv_20d_inr"].append(None)
            columns["vol_20d"].append(None)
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


def _build_splits() -> tuple[pl.DataFrame, pl.DataFrame, ExperimentConfig]:
    all_dates = _business_days(TRAIN_DAYS + HOLDOUT_DAYS, date(2021, 1, 4))
    panel = _build_panel(all_dates)
    train_dates = all_dates[:TRAIN_DAYS]
    holdout_dates = all_dates[TRAIN_DAYS:]
    train_panel = panel.filter(pl.col("trade_date").is_in(train_dates))
    holdout_panel = panel.filter(pl.col("trade_date").is_in(holdout_dates))
    experiment = ExperimentConfig(
        experiment_id="exp_wave5_agent",
        train_start=train_dates[0],
        train_end=train_dates[-1],
        holdout_start=holdout_dates[0],
        holdout_end=holdout_dates[-1],
        universe=UniverseRules(
            series="EQ",
            min_median_turnover_lacs=0.0,
            top_k_liquid=8,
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
    return train_panel, holdout_panel, experiment


# ---------------------------------------------------------------------------
# Minimal .env loader
# ---------------------------------------------------------------------------


def test_load_dotenv_minimal_and_non_overwriting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from stratminer.config import load_dotenv_if_present

    (tmp_path / ".env").write_text(
        '# comment line\n\nALPHA_KEY="quoted value"\nBETA_KEY=plain\nGAMMA_KEY=file\n',
        encoding="utf-8",
    )
    monkeypatch.setenv("GAMMA_KEY", "from-process")
    monkeypatch.delenv("ALPHA_KEY", raising=False)
    monkeypatch.delenv("BETA_KEY", raising=False)

    assert load_dotenv_if_present(tmp_path) is True
    assert os.environ["ALPHA_KEY"] == "quoted value"
    assert os.environ["BETA_KEY"] == "plain"
    assert os.environ["GAMMA_KEY"] == "from-process"
    assert load_dotenv_if_present(tmp_path / "missing") is False


# ---------------------------------------------------------------------------
# TOTP / trading date
# ---------------------------------------------------------------------------


def test_totp_rfc6238_sha1_vectors() -> None:
    # RFC 6238 Appendix B SHA-1 8-digit vectors, truncated to six digits.
    vectors = {
        59: "287082",
        1111111109: "081804",
        1111111111: "050471",
        1234567890: "005924",
        2000000000: "279037",
        20000000000: "353130",
    }
    for timestamp, expected in vectors.items():
        assert compute_totp(TOTP_SECRET, for_time=timestamp) == expected

    assert compute_totp(TOTP_SECRET, for_time=59, digits=8) == "94287082"
    # Whitespace and missing padding are tolerated.
    spaced = " ".join(TOTP_SECRET[i : i + 4] for i in range(0, len(TOTP_SECRET), 4))
    assert compute_totp(spaced, for_time=59) == "287082"


def test_ist_trading_date_rolls_over_at_0600_ist() -> None:
    # 03:00 UTC = 08:30 IST -> same day.
    assert ist_trading_date(datetime(2026, 1, 15, 3, 0, tzinfo=UTC)) == "2026-01-15"
    # 00:00 UTC = 05:30 IST -> token still belongs to the previous session.
    assert ist_trading_date(datetime(2026, 1, 15, 0, 0, tzinfo=UTC)) == "2026-01-14"
    # 00:30 UTC = 06:00 IST -> the new session has started.
    assert ist_trading_date(datetime(2026, 1, 15, 0, 30, tzinfo=UTC)) == "2026-01-15"


def test_kite_configuration_flags() -> None:
    assert is_kite_auto_login_configured(SYNTHETIC_ENV)
    assert is_kite_configured(SYNTHETIC_ENV)
    token_env = {"KITE_API_KEY": "synthetic-api-key", "KITE_ACCESS_TOKEN": "synthetic-token"}
    assert is_kite_configured(token_env)
    assert not is_kite_auto_login_configured(token_env)
    assert not is_kite_configured({})
    incomplete = dict(SYNTHETIC_ENV)
    incomplete.pop("KITE_TOTP_KEY")
    assert not is_kite_auto_login_configured(incomplete)


# ---------------------------------------------------------------------------
# Mocked OAuth auto-login + cache
# ---------------------------------------------------------------------------


class _FakeKite:
    def __init__(self, api_key: str) -> None:
        self.api_key = api_key
        self.request_tokens: list[tuple[str, str | None]] = []
        self.access_token: str | None = None

    def login_url(self) -> str:
        return f"https://kite.zerodha.com/connect/login?api_key={self.api_key}&v=3"

    def generate_session(
        self, request_token: str, api_secret: str | None = None
    ) -> dict[str, Any]:
        self.request_tokens.append((request_token, api_secret))
        return {"access_token": "synthetic-access-token"}

    def set_access_token(self, token: str) -> None:
        self.access_token = token


class _RecordingTransport(httpx.BaseTransport):
    def __init__(self) -> None:
        self.paths: list[str] = []
        self.login_posts = 0
        self.twofa_posts = 0
        self.login_gets = 0

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        self.paths.append(request.url.path)
        if request.url.host == "127.0.0.1":
            raise AssertionError("authenticate_kite must not connect to the redirect URI")

        if request.url.path == "/connect/login":
            self.login_gets += 1
            if self.login_gets == 1:
                return httpx.Response(200, text="<html>login</html>")
            return httpx.Response(
                302,
                headers={
                    "location": "http://127.0.0.1/?request_token=REQ123&status=success"
                },
            )
        if request.url.path == "/api/login":
            self.login_posts += 1
            body = request.content.decode()
            assert "synthetic-user" in body
            return httpx.Response(
                200, json={"status": "success", "data": {"request_id": "RID-1"}}
            )
        if request.url.path == "/api/twofa":
            self.twofa_posts += 1
            body = request.content.decode()
            assert "twofa_type=totp" in body
            return httpx.Response(200, json={"status": "success", "data": {}})
        return httpx.Response(404)


def test_authenticate_kite_mocked_flow_and_cache(tmp_path: Path) -> None:
    cache_path = tmp_path / ".kite_token_cache.json"
    transport = _RecordingTransport()
    fake = _FakeKite("synthetic-api-key")
    client = httpx.Client(transport=transport, follow_redirects=False)

    api_key, access_token = authenticate_kite(
        environ=SYNTHETIC_ENV,
        cache_path=cache_path,
        http_client=client,
        kite_factory=lambda key: fake,
    )
    assert (api_key, access_token) == ("synthetic-api-key", "synthetic-access-token")
    assert transport.login_posts == 1
    assert transport.twofa_posts == 1
    assert fake.request_tokens and fake.request_tokens[0][0] == "REQ123"

    assert cache_path.is_file()
    mode = stat.S_IMODE(cache_path.stat().st_mode)
    assert mode == 0o600
    cached = json.loads(cache_path.read_text(encoding="utf-8"))
    assert cached["trading_date"] == ist_trading_date()
    assert cached["api_key"] == "synthetic-api-key"
    assert cached["access_token"] == "synthetic-access-token"

    class _NoNetworkTransport(httpx.BaseTransport):
        def handle_request(self, request: httpx.Request) -> httpx.Response:
            raise AssertionError("cache hit must not perform any HTTP request")

    second = authenticate_kite(
        environ=SYNTHETIC_ENV,
        cache_path=cache_path,
        http_client=httpx.Client(transport=_NoNetworkTransport()),
        kite_factory=lambda key: _FakeKite(key),
    )
    assert second == ("synthetic-api-key", "synthetic-access-token")


# ---------------------------------------------------------------------------
# End-to-end custom candidate agent workflow
# ---------------------------------------------------------------------------


@requires_bwrap
def test_custom_candidate_agent_workflow(tmp_path: Path) -> None:
    train_panel, holdout_panel, experiment = _build_splits()
    costs = load_costs_config()
    registry_dir = tmp_path / "registry"
    reports_dir = tmp_path / "reports"
    train_parquet = tmp_path / "train_panel.parquet"
    train_panel.write_parquet(train_parquet)

    candidate_path = tmp_path / "agent_momentum.py"
    candidate_path.write_text(CANDIDATE_SOURCE, encoding="utf-8")

    hypothesis = "Cross-sectional 10-day momentum captures medium-term trend persistence."
    spec = StrategySpec(
        name="agent_momentum_10d",
        family="custom",
        params={"window": 10},
        rebalance_freq="W",
        top_n=8,
        min_holding_days=5,
    )

    with TrialRegistry(registry_dir) as registry:
        result = run_custom_candidate_file(
            candidate_path,
            train_parquet,
            spec,
            experiment,
            costs,
            registry,
            use_sandbox=True,
            hypothesis=hypothesis,
            reports_dir=reports_dir,
        )
        trial_id = result.trial_id
        assert result.metadata["sandbox_backend"]

        snapshot = registry.registry_dir / "candidates" / f"{trial_id}.py"
        assert snapshot.is_file()
        assert snapshot.read_text(encoding="utf-8") == CANDIDATE_SOURCE
        assert result.metadata["candidate_path"] == str(snapshot.resolve())
        assert result.metadata["candidate_source_name"] == "agent_momentum.py"
        assert len(result.metadata["candidate_sha256"]) == 64
        assert result.metadata["hypothesis"] == hypothesis

        log_path = reports_dir / experiment.experiment_id / "research_log.jsonl"
        assert log_path.is_file()
        entries = [
            json.loads(line)
            for line in log_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        assert entries and entries[0]["event"] == "mine_candidate"
        assert entries[0]["trial_id"] == trial_id
        assert entries[0]["hypothesis"] == hypothesis
        assert {"sharpe", "cagr", "max_drawdown", "annual_turnover"} <= set(entries[0])

        # Verify WITHOUT custom_signal_fns: the snapshotted .py must be
        # re-loaded and sandboxed through the full Tier 2 suite.
        reports = verify_top_candidates(
            train_panel,
            experiment,
            costs,
            registry,
            trial_ids=[trial_id],
            reports_dir=reports_dir,
        )
        assert len(reports) == 1
        report = reports[0]
        assert report.trial_id == trial_id
        assert report.causality_passed is True
        assert report.trimmed_metrics is not None
        assert report.gates and any(
            gate.name == "causality_perturbation" for gate in report.gates
        )
        assert set(report.cost_regime_metrics) >= {"gross", "statutory", "base", "stress"}
        assert set(report.delay_metrics) == {"next_open", "next_close", "t2_open"}

        log_entries = [
            json.loads(line)
            for line in log_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        verify_entries = [entry for entry in log_entries if entry["event"] == "verify"]
        assert verify_entries
        assert verify_entries[-1]["trial_id"] == trial_id
        assert "overall_passed" in verify_entries[-1]
        assert "failed_gates" in verify_entries[-1]

        history = get_research_history(
            experiment.experiment_id, registry, reports_dir=reports_dir, top=5
        )
        json.dumps(history)
        assert history["experiment_id"] == experiment.experiment_id
        assert history["trial_budget_used"] == 1
        assert history["n_trials"] == 1
        assert history["leaderboard"][0]["trial_id"] == trial_id
        assert history["leaderboard"][0]["hypothesis"] == hypothesis
        assert history["recent_hypotheses"]
        assert history["recent_research_log"]

        inspection = inspect_trial(experiment.experiment_id, trial_id, registry)
        json.dumps(inspection)
        assert inspection["found"] is True
        assert inspection["candidate"]["exists"] is True
        assert inspection["candidate"]["sha256"] == result.metadata["candidate_sha256"]
        assert inspection["verification"] is not None
        assert inspection["verification"]["overall_passed"] == report.overall_passed
        assert inspection["verification"]["cost_regime_metrics"]
        assert inspection["verification"]["trimmed_metrics"] is not None
        assert inspection["verification"]["delay_metrics"]
        gate_count = sum(len(gates) for gates in inspection["gate_diagnostics"].values())
        assert gate_count == inspection["verification"]["gate_count"]

        # Holdout WITHOUT custom_signal_fns: the snapshot must load cleanly.
        holdout_results = evaluate_holdout(
            holdout_panel,
            experiment,
            costs,
            registry,
            trial_ids=[trial_id],
            freeze_now=True,
            reports_dir=reports_dir,
        )
        assert len(holdout_results) == 1
        assert holdout_results[0].trial_id == trial_id
        assert holdout_results[0].tier == "tier2_event"
        assert registry.is_frozen(experiment.experiment_id)
        assert registry.list_holdout_runs(experiment.experiment_id)

        frozen_history = get_research_history(
            experiment.experiment_id, registry, reports_dir=reports_dir
        )
        json.dumps(frozen_history)
        assert frozen_history["frozen"] is True
        assert frozen_history["n_holdout_runs"] == 1


# ---------------------------------------------------------------------------
# CLI smoke tests for the new agent-facing commands
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "args",
    [
        ["history", "--help"],
        ["inspect", "--help"],
        ["scaffold-candidate", "--help"],
        ["kite-test", "--help"],
        ["kite-backfill", "--help"],
    ],
)
def test_agent_cli_help(args: list[str]) -> None:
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


def test_scaffold_candidate_writes_valid_source(tmp_path: Path) -> None:
    from stratminer.sandbox import validate_strategy_source

    out = tmp_path / "starter.py"
    completed = subprocess.run(
        ["uv", "run", "stratminer", "scaffold-candidate", "--out", str(out), "--name", "demo"],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    source = out.read_text(encoding="utf-8")
    assert "def generate_signals(panel, params):" in source
    for column in EQUITY_PANEL_COLUMNS:
        assert column in source
    assert validate_strategy_source(source).ok
