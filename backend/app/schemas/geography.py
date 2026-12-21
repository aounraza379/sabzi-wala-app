"""Pydantic schemas for Geography & Public Guest Discovery endpoints (`06` §4)."""

from __future__ import annotations

import uuid
from datetime import datetime, time
from decimal import Decimal

from pydantic import BaseModel, Field

from app.schemas.common import PaginatedResponse


class CityItem(BaseModel):
    id: uuid.UUID
    slug: str
    name_en: str
    name_ur: str
    timezone: str
    center_lat: float
    center_lng: float


class CitiesResponse(BaseModel):
    items: list[CityItem]


class AreaItem(BaseModel):
    id: uuid.UUID
    city_id: uuid.UUID
    name_en: str
    name_ur: str
    centroid_lat: float
    centroid_lng: float


class AreasResponse(BaseModel):
    city_id: uuid.UUID
    items: list[AreaItem]


class LocationSnapRequest(BaseModel):
    lat: float = Field(..., ge=-90.0, le=90.0)
    lng: float = Field(..., ge=-180.0, le=180.0)
    city_id: uuid.UUID | None = None


class SnappedAreaItem(AreaItem):
    distance_km: float


class LocationSnapResponse(BaseModel):
    snapped: bool
    threshold_km: float
    area: SnappedAreaItem | None = None
    nearest_area: SnappedAreaItem | None = None


class DiscoveryShopSummary(BaseModel):
    seller_id: uuid.UUID
    city_id: uuid.UUID
    area_id: uuid.UUID
    shop_name_en: str
    shop_name_ur: str
    shop_address: str | None
    shop_image_url: str | None = None
    lat: float
    lng: float
    distance_km: float
    is_currently_open: bool
    closed_reason_badge: str | None = None
    pickup_enabled: bool
    delivery_enabled: bool
    delivery_fee_pkr: Decimal
    min_order_amount_pkr: Decimal | None = None
    rating_count: int
    avg_rating: float | None = None


class OpeningHourItem(BaseModel):
    day_of_week: int
    open_time: time
    close_time: time


class ServiceAreaItem(BaseModel):
    area_id: uuid.UUID
    name_en: str
    name_ur: str
    delivery_fee_override_pkr: Decimal | None = None


class SellerCategoryPublicItem(BaseModel):
    id: uuid.UUID
    name_en: str
    name_ur: str
    display_order: int


class DiscoveryShopDetail(BaseModel):
    seller_id: uuid.UUID
    city_id: uuid.UUID
    area_id: uuid.UUID
    shop_name_en: str
    shop_name_ur: str
    shop_address: str | None
    shop_image_url: str | None = None
    lat: float
    lng: float
    distance_km: float | None = None
    is_currently_open: bool
    closed_reason_badge: str | None = None
    pickup_enabled: bool
    delivery_enabled: bool
    max_delivery_radius_km: Decimal | None = None
    default_delivery_fee_pkr: Decimal
    effective_delivery_fee_pkr: Decimal
    min_order_amount_pkr: Decimal | None = None
    rating_count: int
    avg_rating: float | None = None
    opening_hours: list[OpeningHourItem]
    service_areas: list[ServiceAreaItem]
    seller_categories: list[SellerCategoryPublicItem]


class DiscoveryListingItem(BaseModel):
    id: uuid.UUID
    seller_id: uuid.UUID
    global_product_id: uuid.UUID | None = None
    seller_category_id: uuid.UUID
    marketplace_category_id: uuid.UUID | None = None
    title_en: str
    title_ur: str
    description_en: str | None = None
    description_ur: str | None = None
    image_path: str | None = None
    price_pkr: Decimal
    unit_type: str
    custom_unit_label: str | None = None
    normalized_base_unit: str | None = None
    normalized_unit_price_pkr: Decimal | None = None
    stock_mode: str
    stock_qty: Decimal | None = None
    seller_is_available: bool
    effective_is_available: bool


class DiscoverySearchListingItem(DiscoveryListingItem):
    shop_name_en: str
    shop_name_ur: str
    distance_km: float
    is_currently_open: bool


class DiscoverySearchResponse(BaseModel):
    query: str
    shops: list[DiscoveryShopSummary]
    listings: PaginatedResponse[DiscoverySearchListingItem]


class GlobalProductInfo(BaseModel):
    id: uuid.UUID
    marketplace_category_id: uuid.UUID
    canonical_name_en: str
    canonical_name_ur: str
    roman_urdu_aliases: str
    default_unit_type: str
    reference_image_path: str | None = None


class PriceCompareItem(BaseModel):
    listing_id: uuid.UUID
    seller_id: uuid.UUID
    shop_name_en: str
    shop_name_ur: str
    title_en: str
    title_ur: str
    price_pkr: Decimal
    unit_type: str
    normalized_base_unit: str
    normalized_unit_price_pkr: Decimal
    stock_mode: str
    stock_qty: Decimal | None = None
    distance_km: float
    is_currently_open: bool
    delivery_fee_pkr: Decimal


class PriceCompareResponse(PaginatedResponse[PriceCompareItem]):
    global_product: GlobalProductInfo


class ShopReviewItem(BaseModel):
    id: uuid.UUID
    rating: int
    comment_text: str | None = None
    image_paths: list[str]
    reviewer_display_name: str | None = None
    created_at: datetime


class ShopReviewsResponse(PaginatedResponse[ShopReviewItem]):
    seller_id: uuid.UUID
    rating_count: int
    avg_rating: float | None = None
