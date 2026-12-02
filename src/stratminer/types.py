"""Shared contracts for the stratminer platform.

Everything downstream of ingestion (ETL masks, backtesters, miners, the trial
registry and verification reports) speaks these canonical schemas. Keeping them
in one module prevents silent column/dtype drift between the two backtest tiers.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

# ---------------------------------------------------------------------------
# Canonical equity panel schema
# ---------------------------------------------------------------------------

EQUITY_PANEL_COLUMNS: tuple[str, ...] = (
    # identity / calendar
    "trade_date",
    "isin",
    "symbol",
    "series",
    # raw OHLCV
    "open",
    "high",
    "low",
    "close",
    "prev_close",
    "volume",
    "turnover_lacs",
    "deliv_qty",
    "deliv_per",
    # corporate-action adjustment factors
    "price_adj_factor",
    "tr_adj_factor",
    # adjusted prices
    "adj_open",
    "adj_high",
    "adj_low",
    "adj_close",
    "ret_1d",
    # tradability / universe masks
    "eq_mask",
    "liq_mask",
    "limit_lock_mask",
    "tradable_mask",
    # liquidity & microstructure features
    "adv_20d_inr",
    "vol_20d",
    "spread_proxy_bps",
)

CostProfileName = Literal["gross", "mining_light", "statutory", "base", "stress"]
SegmentName = Literal["delivery", "intraday"]
FillMode = Literal["next_open", "next_close", "t2_open"]

RebalanceFreq = Literal["D", "W", "2W", "M"]
Weighting = Literal["equal", "signal", "inv_vol", "direct"]
BacktestTier = Literal["tier1_vectorized", "tier2_event"]
GateStatus = Literal["PASS", "WARN", "FAIL"]


# ---------------------------------------------------------------------------
# Cost model contracts
# ---------------------------------------------------------------------------


class CostSchedule(BaseModel):
    """One segment's per-side statutory rate schedule (fractions unless `_inr`)."""

    model_config = ConfigDict(extra="forbid")

    brokerage_pct: float = Field(ge=0.0)
    brokerage_cap_inr: float = Field(ge=0.0)
    stt_buy_pct: float = Field(ge=0.0)
    stt_sell_pct: float = Field(ge=0.0)
    nse_txn_pct: float = Field(ge=0.0)
    ipft_pct: float = Field(ge=0.0)
    sebi_pct: float = Field(ge=0.0)
    stamp_buy_pct: float = Field(ge=0.0)
    gst_pct: float = Field(ge=0.0)
    dp_charge_per_scrip_inr: float = Field(ge=0.0)


class CostProfileConfig(BaseModel):
    """A named evaluation regime layered on top of a segment schedule."""

    model_config = ConfigDict(extra="forbid")

    description: str = ""
    segment: SegmentName = "delivery"
    fee_model: Literal["zero", "flat", "statutory"] = "statutory"
    flat_fee_bps: float = Field(default=0.0, ge=0.0)
    include_dp: bool = True
    slippage_mult: float = Field(default=0.0, ge=0.0)
    impact_y: float = Field(default=0.0, ge=0.0)
    min_half_spread_bps_large: float = Field(default=0.0, ge=0.0)
    min_half_spread_bps_mid: float = Field(default=0.0, ge=0.0)
    max_adv_participation: float = Field(default=0.02, gt=0.0, le=1.0)


class CostsConfig(BaseModel):
    """Full cost file: per-segment schedules plus named profiles."""

    model_config = ConfigDict(extra="forbid")

    delivery: CostSchedule
    intraday: CostSchedule
    profiles: dict[CostProfileName, CostProfileConfig]

    def get_profile(self, name: CostProfileName) -> CostProfileConfig:
        return self.profiles[name]

    def get_schedule(self, name: CostProfileName) -> CostSchedule:
        return getattr(self, self.profiles[name].segment)


# ---------------------------------------------------------------------------
# Experiment contract
# ---------------------------------------------------------------------------


class UniverseRules(BaseModel):
    model_config = ConfigDict(extra="forbid")

    series: str = "EQ"
    min_median_turnover_lacs: float = Field(ge=0.0)
    top_k_liquid: int = Field(gt=0)
    rebalance_universe_freq: RebalanceFreq = "M"


class VerifyGates(BaseModel):
    model_config = ConfigDict(extra="forbid")

    min_dsr: float = Field(ge=0.0, le=1.0)
    max_pbo: float = Field(ge=0.0, le=1.0)
    trim_top_pct: float = Field(ge=0.0, lt=1.0)
    min_trimmed_sharpe: float
    require_causality_pass: bool = True
    min_trades: int = Field(ge=0)
    min_exposure: float = Field(default=0.0, ge=0.0, le=1.0)
    max_single_year_pnl_share: float | None = Field(default=None, gt=0.0, le=1.0)
    min_positive_years_frac: float = Field(default=0.0, ge=0.0, le=1.0)
    pbo_mode: Literal["experiment", "dedup", "island"] = "experiment"
    pbo_dedup_corr: float = Field(default=0.90, gt=0.0, lt=1.0)


class ExperimentConfig(BaseModel):
    """Pre-registered experiment parameters (dates, universe, gates)."""

    model_config = ConfigDict(extra="forbid")

    experiment_id: str
    train_start: date
    train_end: date
    holdout_start: date
    holdout_end: date
    warmup_calendar_days: int = Field(default=0, ge=0)
    universe: UniverseRules
    initial_capital_inr: float = Field(gt=0.0)
    mining_cost_profile: CostProfileName
    verify_cost_profiles: list[CostProfileName]
    verify_gates: VerifyGates

    @field_validator("train_end")
    @classmethod
    def _train_order(cls, value: date, info: Any) -> date:
        start = info.data.get("train_start")
        if start is not None and value < start:
            raise ValueError("train_end must be on or after train_start")
        return value

    @field_validator("holdout_end")
    @classmethod
    def _holdout_order(cls, value: date, info: Any) -> date:
        start = info.data.get("holdout_start")
        if start is not None and value < start:
            raise ValueError("holdout_end must be on or after holdout_start")
        return value


# ---------------------------------------------------------------------------
# Strategy / backtest contracts
# ---------------------------------------------------------------------------


class StrategySpec(BaseModel):
    """Declarative description of a candidate strategy configuration."""

    model_config = ConfigDict(extra="forbid")

    name: str
    family: str
    params: dict[str, Any] = Field(default_factory=dict)
    rebalance_freq: RebalanceFreq = "W"
    top_n: int = Field(default=15, gt=0)
    weighting: Weighting = "equal"
    max_weight: float = Field(default=0.15, gt=0.0, le=1.0)
    min_holding_days: int = Field(default=5, ge=0)
    rebalance_deadband: float = Field(default=0.0, ge=0.0, lt=0.5)
    long_only: bool = True


class TradeRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    isin: str
    symbol: str
    entry_date: date
    exit_date: date
    shares: int
    entry_price: float
    exit_price: float
    gross_pnl: float
    total_cost: float
    net_pnl: float
    return_pct: float
    holding_days: int


class PerformanceMetrics(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cagr: float
    ann_vol: float
    sharpe: float
    sortino: float
    calmar: float
    max_drawdown: float
    max_dd_duration_days: int
    annual_turnover: float
    avg_holding_days: float
    win_rate: float
    profit_factor: float
    payoff_ratio: float
    exposure: float
    num_trades: int
    total_return: float
    benchmark_cagr: float | None = None
    excess_cagr: float | None = None
    beta: float | None = None
    alpha: float | None = None


class BacktestResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    trial_id: str
    strategy: StrategySpec
    tier: BacktestTier
    cost_profile: CostProfileName
    fill_mode: FillMode
    start_date: date
    end_date: date
    metrics: PerformanceMetrics
    daily_dates: list[date]
    daily_returns: list[float]
    trades: list[TradeRecord] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("daily_returns")
    @classmethod
    def _finite_returns(cls, values: list[float]) -> list[float]:
        for value in values:
            if value != value or value in (float("inf"), float("-inf")):
                raise ValueError("daily_returns must be finite floats")
        return values


class GateCheckResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    passed: bool
    status: GateStatus
    summary: str
    details: dict[str, Any] = Field(default_factory=dict)

    @field_validator("status")
    @classmethod
    def _status_matches_pass(cls, value: str, info: Any) -> str:
        passed = info.data.get("passed")
        if passed is True and value == "FAIL":
            raise ValueError("a passing gate cannot have status FAIL")
        if passed is False and value == "PASS":
            raise ValueError("a failing gate cannot have status PASS")
        return value


class VerificationReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    trial_id: str
    strategy: StrategySpec
    overall_passed: bool
    dsr: float | None = None
    n_eff: float | None = None
    pbo: float | None = None
    causality_passed: bool
    cost_regime_metrics: dict[str, PerformanceMetrics] = Field(default_factory=dict)
    trimmed_metrics: PerformanceMetrics | None = None
    delay_metrics: dict[str, PerformanceMetrics] = Field(default_factory=dict)
    regime_breakdown: dict[str, Any] = Field(default_factory=dict)
    gates: list[GateCheckResult] = Field(default_factory=list)


__all__ = [
    "EQUITY_PANEL_COLUMNS",
    "CostProfileName",
    "SegmentName",
    "FillMode",
    "RebalanceFreq",
    "Weighting",
    "BacktestTier",
    "GateStatus",
    "CostSchedule",
    "CostProfileConfig",
    "CostsConfig",
    "UniverseRules",
    "VerifyGates",
    "ExperimentConfig",
    "StrategySpec",
    "TradeRecord",
    "PerformanceMetrics",
    "BacktestResult",
    "GateCheckResult",
    "VerificationReport",
]
