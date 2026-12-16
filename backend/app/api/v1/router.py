"""Versioned API v1 router."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1.account import router as account_router
from app.api.v1.admin_catalogue import router as admin_catalogue_router
from app.api.v1.admin_governance import router as admin_governance_router
from app.api.v1.admin_ops import router as admin_ops_router
from app.api.v1.auth import router as auth_router
from app.api.v1.cart import router as cart_router
from app.api.v1.discovery import router as discovery_router
from app.api.v1.disputes import router as disputes_router
from app.api.v1.geography import router as geography_router
from app.api.v1.notifications import router as notifications_router
from app.api.v1.orders import router as orders_router
from app.api.v1.seller import router as seller_router
from app.api.v1.seller_listings import router as seller_listings_router
from app.api.v1.seller_orders import router as seller_orders_router

v1_router = APIRouter(prefix="/api/v1")
v1_router.include_router(auth_router)
v1_router.include_router(account_router)
v1_router.include_router(geography_router)
v1_router.include_router(discovery_router)
v1_router.include_router(seller_router)
v1_router.include_router(seller_listings_router)
v1_router.include_router(cart_router)
v1_router.include_router(orders_router)
v1_router.include_router(seller_orders_router)
v1_router.include_router(disputes_router)
v1_router.include_router(notifications_router)
v1_router.include_router(admin_ops_router)
v1_router.include_router(admin_catalogue_router)
v1_router.include_router(admin_governance_router)
