"""Geography & GPS-to-Area snap endpoints (`06` §4)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.errors import AppError
from app.core.rate_limit import RATE_LIMIT_GUEST_DISCOVERY, limiter
from app.schemas.geography import (
    AreaItem,
    AreasResponse,
    CitiesResponse,
    CityItem,
    LocationSnapRequest,
    LocationSnapResponse,
    SnappedAreaItem,
)
from app.services.geo import haversine_km_sql

router = APIRouter(tags=["geography"])


@router.get("/cities", response_model=CitiesResponse)
async def list_cities(
    response: Response,
    session: AsyncSession = Depends(get_db),
) -> CitiesResponse:
    """List all active cities (`cities WHERE is_active = TRUE`)."""
    rows = (
        await session.execute(
            text(
                """
                SELECT id, slug, name_en, name_ur, timezone, center_lat, center_lng
                FROM public.cities
                WHERE is_active = TRUE
                ORDER BY name_en ASC, id ASC
                """
            )
        )
    ).mappings().all()

    response.headers["Cache-Control"] = "public, max-age=300"
    return CitiesResponse(
        items=[
            CityItem(
                id=row["id"],
                slug=row["slug"],
                name_en=row["name_en"],
                name_ur=row["name_ur"],
                timezone=row["timezone"],
                center_lat=float(row["center_lat"]),
                center_lng=float(row["center_lng"]),
            )
            for row in rows
        ]
    )


@router.get("/cities/{city_id}/areas", response_model=AreasResponse)
async def list_city_areas(
    city_id: uuid.UUID,
    response: Response,
    session: AsyncSession = Depends(get_db),
) -> AreasResponse:
    """List active neighborhoods for an active city."""
    city_exists = (
        await session.execute(
            text("SELECT 1 FROM public.cities WHERE id = :city_id AND is_active = TRUE"),
            {"city_id": city_id},
        )
    ).scalar_one_or_none()
    if city_exists is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Active city not found.")

    rows = (
        await session.execute(
            text(
                """
                SELECT id, city_id, name_en, name_ur, centroid_lat, centroid_lng
                FROM public.faisalabad_areas
                WHERE city_id = :city_id AND is_active = TRUE
                ORDER BY name_en ASC, id ASC
                """
            ),
            {"city_id": city_id},
        )
    ).mappings().all()

    response.headers["Cache-Control"] = "public, max-age=300"
    return AreasResponse(
        city_id=city_id,
        items=[
            AreaItem(
                id=row["id"],
                city_id=row["city_id"],
                name_en=row["name_en"],
                name_ur=row["name_ur"],
                centroid_lat=float(row["centroid_lat"]),
                centroid_lng=float(row["centroid_lng"]),
            )
            for row in rows
        ],
    )


@router.post("/locations/snap", response_model=LocationSnapResponse)
@limiter.limit(RATE_LIMIT_GUEST_DISCOVERY)
async def snap_location(
    request: Request,
    response: Response,
    payload: LocationSnapRequest,
    session: AsyncSession = Depends(get_db),
) -> LocationSnapResponse:
    """Snap GPS coordinates to the nearest active area centroid within threshold (`04` §4.8)."""
    threshold_raw = (
        await session.execute(
            text(
                """
                SELECT gps_snap_threshold_km
                FROM public.platform_settings
                WHERE singleton_key = 'default'
                """
            )
        )
    ).scalar_one_or_none()
    threshold_km = float(threshold_raw) if threshold_raw is not None else 3.0

    dist_sql = haversine_km_sql("a.centroid_lat", "a.centroid_lng")
    city_filter = "AND a.city_id = :city_id" if payload.city_id is not None else ""
    params: dict[str, object] = {"lat": payload.lat, "lng": payload.lng}
    if payload.city_id is not None:
        params["city_id"] = payload.city_id

    row = (
        await session.execute(
            text(
                f"""
                SELECT a.id, a.city_id, a.name_en, a.name_ur,
                       a.centroid_lat, a.centroid_lng,
                       {dist_sql} AS distance_km
                FROM public.faisalabad_areas a
                JOIN public.cities c ON c.id = a.city_id
                WHERE a.is_active = TRUE
                  AND c.is_active = TRUE
                  {city_filter}
                ORDER BY distance_km ASC, a.id ASC
                LIMIT 1
                """
            ),
            params,
        )
    ).mappings().first()

    if row is None:
        return LocationSnapResponse(
            snapped=False,
            threshold_km=threshold_km,
            area=None,
            nearest_area=None,
        )

    distance_km = round(float(row["distance_km"]), 3)
    nearest = SnappedAreaItem(
        id=row["id"],
        city_id=row["city_id"],
        name_en=row["name_en"],
        name_ur=row["name_ur"],
        centroid_lat=float(row["centroid_lat"]),
        centroid_lng=float(row["centroid_lng"]),
        distance_km=distance_km,
    )
    snapped = distance_km <= threshold_km
    return LocationSnapResponse(
        snapped=snapped,
        threshold_km=threshold_km,
        area=nearest if snapped else None,
        nearest_area=nearest,
    )
