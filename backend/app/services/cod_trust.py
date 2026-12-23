"""Smart COD Trust & Strike System service (Milestone 2).

All database helpers perform unlocked SELECTs only, preserving the canonical
lock hierarchy (`user_profiles -> seller_profiles -> orders -> scheduled_jobs ->
seller_listings -> stock_movements`).
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.auth import CodTrustSummary, CodTrustTier

_TWO_DP = Decimal("0.01")
_ROLLING_WINDOW_DAYS = 30


def _q2(val: Any) -> Decimal:
    return Decimal(str(val)).quantize(_TWO_DP, rounding=ROUND_HALF_UP)


@dataclass(frozen=True, slots=True)
class CodTrustSettings:
    """Configurable Smart COD Trust thresholds from `public.platform_settings`."""

    cod_new_user_cap_pkr: Decimal = Decimal("2000.00")
    cod_trusted_cap_pkr: Decimal = Decimal("10000.00")
    cod_watchlist_cap_pkr: Decimal = Decimal("1500.00")
    cod_trusted_min_orders: int = 2
    cod_pickup_only_strikes: int = 2
    cod_auto_restrict_strikes: int = 3
    cod_auto_restrict_days: int = 7


@dataclass(frozen=True, slots=True)
class CodTrustResult:
    """Computed COD trust state for a customer."""

    tier: CodTrustTier
    completed_orders: int
    verified_refusals_30d: int
    max_cod_pkr: Decimal

    def to_schema(self) -> CodTrustSummary:
        return CodTrustSummary(
            tier=self.tier,
            completed_orders=self.completed_orders,
            verified_refusals_30d=self.verified_refusals_30d,
            max_cod_pkr=self.max_cod_pkr,
        )


def evaluate_cod_trust_tier(
    completed_orders: int,
    verified_refusals_30d: int,
    settings: CodTrustSettings,
) -> CodTrustResult:
    """Pure tier computation from completed order count, 30-day verified refusals, and settings."""
    completed = max(0, int(completed_orders))
    refusals = max(0, int(verified_refusals_30d))

    if refusals >= settings.cod_pickup_only_strikes:
        tier: CodTrustTier = "PICKUP_ONLY"
        max_cod = _q2(settings.cod_watchlist_cap_pkr)
    elif refusals >= 1:
        tier = "WATCHLIST"
        max_cod = _q2(settings.cod_watchlist_cap_pkr)
    elif completed >= settings.cod_trusted_min_orders:
        tier = "TRUSTED"
        max_cod = _q2(settings.cod_trusted_cap_pkr)
    else:
        tier = "NEW"
        max_cod = _q2(settings.cod_new_user_cap_pkr)

    return CodTrustResult(
        tier=tier,
        completed_orders=completed,
        verified_refusals_30d=refusals,
        max_cod_pkr=max_cod,
    )


async def load_cod_trust_settings(session: AsyncSession) -> CodTrustSettings:
    """Load Smart COD trust thresholds from singleton `public.platform_settings` (unlocked SELECT)."""
    row = (
        await session.execute(
            text(
                """
                SELECT
                    cod_new_user_cap_pkr,
                    cod_trusted_cap_pkr,
                    cod_watchlist_cap_pkr,
                    cod_trusted_min_orders,
                    cod_pickup_only_strikes,
                    cod_auto_restrict_strikes,
                    cod_auto_restrict_days
                FROM public.platform_settings
                WHERE singleton_key = 'default'
                """
            )
        )
    ).mappings().first()

    if row is None:
        return CodTrustSettings()

    return CodTrustSettings(
        cod_new_user_cap_pkr=_q2(row["cod_new_user_cap_pkr"]),
        cod_trusted_cap_pkr=_q2(row["cod_trusted_cap_pkr"]),
        cod_watchlist_cap_pkr=_q2(row["cod_watchlist_cap_pkr"]),
        cod_trusted_min_orders=int(row["cod_trusted_min_orders"]),
        cod_pickup_only_strikes=int(row["cod_pickup_only_strikes"]),
        cod_auto_restrict_strikes=int(row["cod_auto_restrict_strikes"]),
        cod_auto_restrict_days=int(row["cod_auto_restrict_days"]),
    )


def _normalize_now(now: datetime | None) -> datetime:
    ts = now or datetime.now(timezone.utc)
    if ts.tzinfo is None:
        return ts.replace(tzinfo=timezone.utc)
    return ts.astimezone(timezone.utc)


async def compute_customer_cod_trust(
    session: AsyncSession,
    customer_id: uuid.UUID,
    now: datetime | None = None,
    *,
    settings: CodTrustSettings | None = None,
) -> CodTrustResult:
    """Compute a single customer's COD trust tier using unlocked SELECTs."""
    ts = _normalize_now(now)
    window_start = ts - timedelta(days=_ROLLING_WINDOW_DAYS)
    cfg = settings if settings is not None else await load_cod_trust_settings(session)

    row = (
        await session.execute(
            text(
                """
                SELECT
                    COUNT(*) FILTER (WHERE order_status = 'COMPLETED') AS completed_orders,
                    COUNT(*) FILTER (
                        WHERE order_status = 'FAILED_HANDOVER'
                          AND failed_handover_admin_status = 'VERIFIED_CUSTOMER_CAUSED'
                          AND failed_handover_at >= :window_start
                    ) AS verified_refusals_30d
                FROM public.orders
                WHERE customer_id = :customer_id
                """
            ),
            {"customer_id": customer_id, "window_start": window_start},
        )
    ).mappings().one()

    return evaluate_cod_trust_tier(
        completed_orders=int(row["completed_orders"]),
        verified_refusals_30d=int(row["verified_refusals_30d"]),
        settings=cfg,
    )


async def compute_customers_cod_trust_batch(
    session: AsyncSession,
    customer_ids: Sequence[uuid.UUID],
    now: datetime | None = None,
    *,
    settings: CodTrustSettings | None = None,
) -> dict[uuid.UUID, CodTrustResult]:
    """Batch-compute COD trust tiers for multiple customers in one unlocked query."""
    unique_ids = list(dict.fromkeys(customer_ids))
    if not unique_ids:
        return {}

    ts = _normalize_now(now)
    window_start = ts - timedelta(days=_ROLLING_WINDOW_DAYS)
    cfg = settings if settings is not None else await load_cod_trust_settings(session)

    rows = (
        await session.execute(
            text(
                """
                SELECT
                    customer_id,
                    COUNT(*) FILTER (WHERE order_status = 'COMPLETED') AS completed_orders,
                    COUNT(*) FILTER (
                        WHERE order_status = 'FAILED_HANDOVER'
                          AND failed_handover_admin_status = 'VERIFIED_CUSTOMER_CAUSED'
                          AND failed_handover_at >= :window_start
                    ) AS verified_refusals_30d
                FROM public.orders
                WHERE customer_id = ANY(:customer_ids)
                GROUP BY customer_id
                """
            ),
            {"customer_ids": unique_ids, "window_start": window_start},
        )
    ).mappings().all()

    counts_by_id: dict[uuid.UUID, tuple[int, int]] = {
        r["customer_id"]: (int(r["completed_orders"]), int(r["verified_refusals_30d"]))
        for r in rows
    }

    return {
        cid: evaluate_cod_trust_tier(
            completed_orders=counts_by_id.get(cid, (0, 0))[0],
            verified_refusals_30d=counts_by_id.get(cid, (0, 0))[1],
            settings=cfg,
        )
        for cid in unique_ids
    }
