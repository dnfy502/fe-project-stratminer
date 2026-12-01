"""Exact Indian NSE cash-equity cost model.

Every rupee charged by the exchange, the depository and the broker is modelled
explicitly so Tier 2 verification can be audited bar by bar against a contract
note. Tier 1 uses :func:`effective_one_way_rate` to collapse the same schedule
into a single fractional rate for the vectorised core.

Units
-----
All schedule rates in :class:`~stratminer.types.CostSchedule` are **fractions of
traded notional** except the ``*_inr`` fields, which are absolute rupees. Output
``*_bps`` values are basis points of notional (1 bp = 1/10,000).
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Literal

from ..types import CostProfileConfig, CostSchedule

__all__ = [
    "OrderCostBreakdown",
    "compute_order_cost",
    "effective_one_way_rate",
]


@dataclass(slots=True)
class OrderCostBreakdown:
    """Itemised rupee cost of a single order.

    ``notional_inr`` is the traded value **before** costs. ``total_cost`` is the
    sum of every component (including slippage) and ``total_bps`` expresses it
    as basis points of ``notional_inr``.
    """

    notional_inr: float
    side: Literal["buy", "sell"]
    brokerage: float
    stt: float
    nse_txn: float
    ipft: float
    sebi: float
    stamp_duty: float
    gst: float
    dp_charge: float
    slippage: float
    total_cost: float
    total_bps: float

    def as_dict(self) -> dict[str, object]:
        """Plain-dict view (useful for JSON logs and registry metadata)."""

        return asdict(self)


def _zero(notional_inr: float, side: Literal["buy", "sell"]) -> OrderCostBreakdown:
    return OrderCostBreakdown(
        notional_inr=0.0,
        side=side,
        brokerage=0.0,
        stt=0.0,
        nse_txn=0.0,
        ipft=0.0,
        sebi=0.0,
        stamp_duty=0.0,
        gst=0.0,
        dp_charge=0.0,
        slippage=0.0,
        total_cost=0.0,
        total_bps=0.0,
    )


def _slippage(
    notional_inr: float,
    profile: CostProfileConfig,
    *,
    spread_proxy_bps: float,
    vol_20d: float,
    adv_20d_inr: float,
    is_large_cap: bool,
) -> float:
    """Half-spread + square-root market-impact cost in rupees."""

    if profile.slippage_mult <= 0.0 or notional_inr <= 0.0:
        return 0.0

    min_half = (
        profile.min_half_spread_bps_large if is_large_cap else profile.min_half_spread_bps_mid
    )
    half_spread_bps = max(float(spread_proxy_bps) / 2.0, float(min_half))
    participation = min(notional_inr / max(float(adv_20d_inr), 1.0), 1.0)
    impact_frac = float(profile.impact_y) * max(float(vol_20d), 0.0) * math.sqrt(participation)
    return notional_inr * float(profile.slippage_mult) * (
        half_spread_bps / 10_000.0 + impact_frac
    )


def compute_order_cost(
    notional_inr: float,
    side: Literal["buy", "sell"],
    profile: CostProfileConfig,
    schedule: CostSchedule,
    *,
    is_new_sell_scrip_today: bool = True,
    spread_proxy_bps: float = 10.0,
    vol_20d: float = 0.02,
    adv_20d_inr: float = 1e8,
    is_large_cap: bool = True,
) -> OrderCostBreakdown:
    """Compute the exact rupee cost of one buy or sell order.

    Parameters
    ----------
    notional_inr:
        Traded value before costs. A non-positive notional (e.g. a zero-share
        rounding result) returns a zero breakdown with zero slippage.
    side:
        ``"buy"`` or ``"sell"``.
    profile:
        Named regime: ``gross`` (nothing), ``mining_light`` (flat bps),
        ``statutory``/``base``/``stress`` (full statutory schedule).
    schedule:
        The segment rate card (delivery or intraday).
    is_new_sell_scrip_today:
        Whether this is the first sell of this scrip on this trading day. DP is
        charged at most once per scrip per day, so repeated partial sells must
        pass ``False`` after the first fill.

    Notes
    -----
    * ``gross`` returns all-zero fees *and* zero slippage (``slippage_mult=0``).
    * ``mining_light`` books its flat fee in the ``brokerage`` line and pays no
      DP (``include_dp=False``).
    * STT is charged on both legs for delivery (0.10% each) but only on the sell
      leg for intraday; stamp duty only on buys.
    * GST is levied on brokerage + exchange transaction + IPFT + SEBI fees (not
      on STT, stamp duty, DP or slippage).
    """

    side_lit: Literal["buy", "sell"] = "sell" if side == "sell" else "buy"

    if notional_inr <= 0.0 or not math.isfinite(notional_inr):
        return _zero(notional_inr, side_lit)

    slippage = _slippage(
        notional_inr,
        profile,
        spread_proxy_bps=spread_proxy_bps,
        vol_20d=vol_20d,
        adv_20d_inr=adv_20d_inr,
        is_large_cap=is_large_cap,
    )

    if profile.fee_model == "zero":
        return OrderCostBreakdown(
            notional_inr=notional_inr,
            side=side_lit,
            brokerage=0.0,
            stt=0.0,
            nse_txn=0.0,
            ipft=0.0,
            sebi=0.0,
            stamp_duty=0.0,
            gst=0.0,
            dp_charge=0.0,
            slippage=slippage,
            total_cost=slippage,
            total_bps=slippage / notional_inr * 10_000.0,
        )

    if profile.fee_model == "flat":
        brokerage = notional_inr * float(profile.flat_fee_bps) / 10_000.0
        dp = (
            float(schedule.dp_charge_per_scrip_inr)
            if side_lit == "sell" and profile.include_dp and is_new_sell_scrip_today
            else 0.0
        )
        total = brokerage + dp + slippage
        return OrderCostBreakdown(
            notional_inr=notional_inr,
            side=side_lit,
            brokerage=brokerage,
            stt=0.0,
            nse_txn=0.0,
            ipft=0.0,
            sebi=0.0,
            stamp_duty=0.0,
            gst=0.0,
            dp_charge=dp,
            slippage=slippage,
            total_cost=total,
            total_bps=total / notional_inr * 10_000.0,
        )

    # --- statutory schedule -------------------------------------------------
    if schedule.brokerage_cap_inr > 0.0:
        brokerage = min(float(schedule.brokerage_cap_inr), notional_inr * schedule.brokerage_pct)
    else:
        brokerage = notional_inr * schedule.brokerage_pct

    stt = notional_inr * (schedule.stt_buy_pct if side_lit == "buy" else schedule.stt_sell_pct)
    nse_txn = notional_inr * schedule.nse_txn_pct
    ipft = notional_inr * schedule.ipft_pct
    sebi = notional_inr * schedule.sebi_pct
    stamp_duty = notional_inr * schedule.stamp_buy_pct if side_lit == "buy" else 0.0
    gst = schedule.gst_pct * (brokerage + nse_txn + ipft + sebi)
    dp = (
        float(schedule.dp_charge_per_scrip_inr)
        if side_lit == "sell" and profile.include_dp and is_new_sell_scrip_today
        else 0.0
    )

    total = brokerage + stt + nse_txn + ipft + sebi + stamp_duty + gst + dp + slippage
    return OrderCostBreakdown(
        notional_inr=notional_inr,
        side=side_lit,
        brokerage=brokerage,
        stt=stt,
        nse_txn=nse_txn,
        ipft=ipft,
        sebi=sebi,
        stamp_duty=stamp_duty,
        gst=gst,
        dp_charge=dp,
        slippage=slippage,
        total_cost=total,
        total_bps=total / notional_inr * 10_000.0,
    )


def effective_one_way_rate(
    side: Literal["buy", "sell"],
    profile: CostProfileConfig,
    schedule: CostSchedule,
    *,
    avg_ticket_inr: float = 100_000.0,
    spread_proxy_bps: float = 10.0,
    vol_20d: float = 0.02,
    adv_20d_inr: float = 1e8,
) -> float:
    """Collapse a schedule into a single fractional one-way cost rate.

    Used by the Tier 1 vectorised engine, which deducts costs proportionally to
    turnover rather than per order. The fixed DP charge is deliberately excluded
    (it is a per-scrip event, not a rate) and therefore only Tier 2 can charge
    it; at institutional ticket sizes the difference is negligible.
    """

    if avg_ticket_inr <= 0.0 or not math.isfinite(avg_ticket_inr):
        return 0.0
    if profile.fee_model == "zero" and profile.slippage_mult <= 0.0:
        return 0.0

    breakdown = compute_order_cost(
        avg_ticket_inr,
        side,
        profile,
        schedule,
        is_new_sell_scrip_today=False,
        spread_proxy_bps=spread_proxy_bps,
        vol_20d=vol_20d,
        adv_20d_inr=adv_20d_inr,
    )
    return breakdown.total_cost / avg_ticket_inr
