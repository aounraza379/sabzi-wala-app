"""Geography, SQL Haversine, and Asia/Karachi open-status helpers (`04` §4.8, `06` §4.1)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timezone
from zoneinfo import ZoneInfo

DEFAULT_TIMEZONE = "Asia/Karachi"


def haversine_km_sql(lat_col: str, lng_col: str, lat_param: str = "lat", lng_param: str = "lng") -> str:
    """Return a numerically stable SQL Haversine distance expression in kilometers."""
    return (
        "6371.0 * 2.0 * ASIN(SQRT("
        f"POWER(SIN(RADIANS(({lat_col} - :{lat_param}) / 2.0)), 2) + "
        f"COS(RADIANS(:{lat_param})) * COS(RADIANS({lat_col})) * "
        f"POWER(SIN(RADIANS(({lng_col} - :{lng_param}) / 2.0)), 2)"
        "))"
    )


@dataclass(frozen=True, slots=True)
class LocalClockSnapshot:
    """UTC + city-local date/weekday/time snapshot for deterministic open-status evaluation."""

    now_utc: datetime
    local_date: date
    local_dow: int  # 0 = Monday .. 6 = Sunday (matches Python weekday() & 05 §4 #12)
    local_time: time


def get_local_clock(
    tz_name: str = DEFAULT_TIMEZONE,
    *,
    now_utc: datetime | None = None,
) -> LocalClockSnapshot:
    """Compute city-local date, day_of_week (0=Mon..6=Sun), and wall-clock time."""
    current_utc = now_utc or datetime.now(timezone.utc)
    if current_utc.tzinfo is None:
        current_utc = current_utc.replace(tzinfo=timezone.utc)
    try:
        tz = ZoneInfo(tz_name)
    except Exception:
        tz = ZoneInfo(DEFAULT_TIMEZONE)
    local_dt = current_utc.astimezone(tz)
    return LocalClockSnapshot(
        now_utc=current_utc,
        local_date=local_dt.date(),
        local_dow=local_dt.weekday(),
        local_time=local_dt.time().replace(tzinfo=None),
    )


def compute_open_status_sql(seller_alias: str = "sp") -> str:
    """SQL boolean expression for `is_currently_open` (`06` §4.1)."""
    return f"""(
        {seller_alias}.is_manually_open = TRUE
        AND ({seller_alias}.temp_closed_until IS NULL OR {seller_alias}.temp_closed_until <= :now_utc)
        AND NOT (
            {seller_alias}.vacation_start_date IS NOT NULL
            AND {seller_alias}.vacation_end_date IS NOT NULL
            AND :local_date BETWEEN {seller_alias}.vacation_start_date AND {seller_alias}.vacation_end_date
        )
        AND EXISTS (
            SELECT 1
            FROM public.seller_opening_hours soh
            WHERE soh.seller_id = {seller_alias}.id
              AND soh.day_of_week = :local_dow
              AND :local_time >= soh.open_time
              AND :local_time < soh.close_time
        )
    )"""


def compute_closed_reason_badge_sql(seller_alias: str = "sp") -> str:
    """SQL CASE expression returning NULL when open or a canonical closed badge."""
    open_expr = compute_open_status_sql(seller_alias)
    return f"""CASE
        WHEN {open_expr} THEN NULL
        WHEN {seller_alias}.vacation_start_date IS NOT NULL
             AND {seller_alias}.vacation_end_date IS NOT NULL
             AND :local_date BETWEEN {seller_alias}.vacation_start_date AND {seller_alias}.vacation_end_date
            THEN 'ON_VACATION'
        WHEN {seller_alias}.temp_closed_until IS NOT NULL
             AND {seller_alias}.temp_closed_until > :now_utc
            THEN 'TEMPORARILY_CLOSED'
        WHEN {seller_alias}.is_manually_open = FALSE
            THEN 'MANUALLY_CLOSED'
        ELSE 'OUTSIDE_OPENING_HOURS'
    END"""


def compute_avg_rating(rating_sum: int, rating_count: int) -> float | None:
    """Compute rounded average rating or None when unrated."""
    if rating_count <= 0:
        return None
    return round(rating_sum / rating_count, 2)
