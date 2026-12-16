"""Self-contained 3-stage Sabzi Wala backend demo runner (Milestone M11).

Default mode runs directly against the FastAPI ASGI app (`httpx.ASGITransport`)
with:
  - Ephemeral ES256 JWT keys + in-memory mock JWKS (no live Supabase Auth calls)
  - Mocked Supabase Storage upload/download URL signers
  - Pinned open-hours UTC clock (12:00 PKT / 07:00 UTC) so shop hours pass 24/7
  - A single `sabziwala_api_role` connection wrapped in an outer rollback
    transaction (`join_transaction_mode="create_savepoint"`), leaving ZERO
    persisted rows in Supabase

Optional live-server mode (`--base-url`) executes the same HTTP flow against a
running API server using caller-supplied bearer tokens.

Usage:
    python scripts/run_backend_demo.py
    python scripts/run_backend_demo.py --base-url http://127.0.0.1:8000 \\
        --seller-token <jwt> --admin-token <jwt> --customer-token <jwt>
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
import uuid
from collections.abc import AsyncIterator
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy.ext.asyncio import AsyncSession

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.api import deps as api_deps  # noqa: E402
from app.api.v1 import (  # noqa: E402
    admin_catalogue,
    admin_governance,
    admin_ops,
    cart as cart_router,
    discovery as discovery_router,
    disputes as disputes_router,
    notifications as notifications_router,
    orders as orders_router,
    seller as seller_router,
    seller_orders as seller_orders_router,
)
from app.core.config import Settings, get_settings  # noqa: E402
from app.core.db import create_db_engine, get_db  # noqa: E402
from app.core.rate_limit import limiter  # noqa: E402
from app.core.security import JWKSClient  # noqa: E402
from app.main import create_app  # noqa: E402
from app.services.storage import (  # noqa: E402
    SIGNED_UPLOAD_EXPIRES_SECONDS,
    VERIFICATION_DOCS_BUCKET,
    SignedUploadUrlResult,
)
from scripts.seed_super_admin import seed_super_admin_in_session  # noqa: E402

# 2026-12-16 07:00:00 UTC == 12:00:00 Asia/Karachi (PKT, UTC+5), Wednesday (dow=2)
DEMO_NOW_UTC = datetime(2026, 12, 16, 7, 0, 0, tzinfo=timezone.utc)


class DemoStepError(RuntimeError):
    """Raised when any demo HTTP step returns an unexpected status or payload."""


class _EphemeralES256Auth:
    """Self-contained ES256 keypair + mock JWKS client for ASGI demo mode."""

    def __init__(self, settings: Settings, kid: str = "demo-es256-kid-1") -> None:
        self._settings = settings
        self.kid = kid
        self._private_key = ec.generate_private_key(ec.SECP256R1())
        public_key = self._private_key.public_key()
        jwk_dict = json.loads(jwt.algorithms.ECAlgorithm.to_jwk(public_key))
        jwk_dict["kid"] = self.kid
        jwk_dict["alg"] = "ES256"
        jwk_dict["use"] = "sig"
        self.jwks_payload: dict[str, Any] = {"keys": [jwk_dict]}

    def make_jwks_client(self) -> JWKSClient:
        payload = self.jwks_payload

        def _handler(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json=payload)

        mock_http = httpx.AsyncClient(transport=httpx.MockTransport(_handler))
        return JWKSClient(
            "https://demo-mock.supabase.local/auth/v1/.well-known/jwks.json",
            http_client=mock_http,
        )

    def mint_token(self, *, user_id: uuid.UUID, email: str) -> str:
        now_ts = int(time.time())
        claims = {
            "sub": str(user_id),
            "email": email,
            "iat": now_ts,
            "exp": now_ts + 600,
            "iss": f"{self._settings.SUPABASE_URL.rstrip('/')}/auth/v1",
            "aud": "authenticated",
        }
        return jwt.encode(
            claims,
            self._private_key,
            algorithm="ES256",
            headers={"kid": self.kid, "alg": "ES256"},
        )


def _format_step(
    step_num: int,
    method: str,
    path: str,
    status_code: int,
    summary: str,
    *,
    verbose: bool,
) -> None:
    if verbose:
        print(f"[STEP {step_num:02d}] {method} {path} -> HTTP {status_code} | {summary}")


def _assert_status(
    step_num: int,
    method: str,
    path: str,
    resp: httpx.Response,
    expected: int | tuple[int, ...],
) -> Any:
    allowed = (expected,) if isinstance(expected, int) else expected
    if resp.status_code not in allowed:
        body_preview = resp.text[:400].replace("\n", " ")
        raise DemoStepError(
            f"[STEP {step_num:02d}] {method} {path} failed: "
            f"expected HTTP {allowed}, got {resp.status_code} | {body_preview}"
        )
    return resp.json()


async def run_demo_flow(
    client: httpx.AsyncClient,
    *,
    seller_headers: dict[str, str],
    admin_headers: dict[str, str],
    customer_headers: dict[str, str],
    verbose: bool = True,
) -> dict[str, Any]:
    """Execute the full 3-stage Sabzi Wala backend demo over an HTTPX client."""
    step = 0
    run_tag = uuid.uuid4().hex[:8]

    # =========================================================================
    # Stage 1: Guest Discovery
    # =========================================================================
    step += 1
    path = "/api/v1/cities"
    resp = await client.get(path)
    cities_data = _assert_status(step, "GET", path, resp, 200)
    cities = cities_data.get("items", [])
    if not cities:
        raise DemoStepError("No active cities found in database.")
    city = next((c for c in cities if c.get("slug") == "faisalabad"), cities[0])
    city_id = city["id"]
    _format_step(step, "GET", path, resp.status_code, f"cities={len(cities)}, selected={city['name_en']}", verbose=verbose)

    step += 1
    path = f"/api/v1/cities/{city_id}/areas"
    resp = await client.get(path)
    areas_data = _assert_status(step, "GET", path, resp, 200)
    areas = areas_data.get("items", [])
    if not areas:
        raise DemoStepError(f"No active areas found for city_id={city_id}.")
    area = areas[0]
    area_id = area["id"]
    area_lat = float(area["centroid_lat"])
    area_lng = float(area["centroid_lng"])
    _format_step(step, "GET", path, resp.status_code, f"areas={len(areas)}, selected={area['name_en']}", verbose=verbose)

    step += 1
    path = "/api/v1/discovery/shops"
    discovery_params = {
        "city_id": city_id,
        "fulfilment_type": "DELIVERY",
        "area_id": area_id,
        "lat": area_lat,
        "lng": area_lng,
    }
    resp = await client.get(path, params=discovery_params)
    guest_shops = _assert_status(step, "GET", path, resp, 200)
    _format_step(step, "GET", path, resp.status_code, f"guest_visible_shops={guest_shops.get('total', 0)}", verbose=verbose)

    # =========================================================================
    # Stage 2: Seller Onboarding -> Admin Approval -> Shop & Listing Setup
    # =========================================================================
    step += 1
    path = "/api/v1/auth/me?session_login=true"
    resp = await client.get(path, headers=seller_headers)
    seller_me = _assert_status(step, "GET", path, resp, 200)
    _format_step(step, "GET", path, resp.status_code, f"seller_user_id={seller_me['user_id']}", verbose=verbose)

    step += 1
    path = "/api/v1/seller/onboarding/upload-url"
    resp = await client.post(
        path,
        headers=seller_headers,
        json={
            "doc_type": "CNIC_FRONT",
            "mime_type": "image/jpeg",
            "file_size_bytes": 102400,
        },
    )
    upload_data = _assert_status(step, "POST", path, resp, 200)
    doc_storage_path = upload_data["storage_path"]
    _format_step(step, "POST", path, resp.status_code, f"bucket={upload_data['bucket']}", verbose=verbose)

    step += 1
    path = "/api/v1/seller/onboarding"
    shop_name_en = f"Faisalabad Fresh Mandi {run_tag}"
    resp = await client.post(
        path,
        headers=seller_headers,
        json={
            "city_id": city_id,
            "area_id": area_id,
            "shop_name_en": shop_name_en,
            "shop_name_ur": f"فیصل آباد تازہ منڈی {run_tag}",
            "owner_full_name": "Demo Seller Owner",
            "contact_phone": "+923001112233",
            "shop_address": "Shop 12, Main Sabzi Bazaar, Faisalabad",
            "lat": area_lat,
            "lng": area_lng,
            "pickup_enabled": True,
            "delivery_enabled": True,
            "max_delivery_radius_km": "10.00",
            "default_delivery_fee_pkr": "50.00",
            "min_order_amount_pkr": "100.00",
            "documents": [
                {
                    "doc_type": "CNIC_FRONT",
                    "storage_path": doc_storage_path,
                    "mime_type": "image/jpeg",
                    "file_size_bytes": 102400,
                }
            ],
            "request_reason": "Demo seller onboarding",
        },
    )
    onboarding_data = _assert_status(step, "POST", path, resp, 201)
    seller_id = onboarding_data["seller_id"]
    verification_request_id = onboarding_data["verification_request"]["id"]
    _format_step(
        step,
        "POST",
        path,
        resp.status_code,
        f"seller_id={seller_id}, status={onboarding_data['verification_status']}",
        verbose=verbose,
    )

    step += 1
    path = "/api/v1/admin/sellers/verification-queue"
    resp = await client.get(path, headers=admin_headers)
    queue_data = _assert_status(step, "GET", path, resp, 200)
    queue_seller_ids = {item["seller_id"] for item in queue_data.get("items", [])}
    if seller_id not in queue_seller_ids:
        raise DemoStepError(f"Seller {seller_id} not found in admin verification queue.")
    _format_step(step, "GET", path, resp.status_code, f"queue_total={queue_data.get('total', 0)}", verbose=verbose)

    step += 1
    path = f"/api/v1/admin/sellers/verification-requests/{verification_request_id}/decision"
    resp = await client.post(
        path,
        headers=admin_headers,
        json={"decision": "APPROVE", "reason": "Verified during demo"},
    )
    decision_data = _assert_status(step, "POST", path, resp, 200)
    if decision_data["seller_verification_status"] != "VERIFIED_ACTIVE":
        raise DemoStepError(
            f"Expected VERIFIED_ACTIVE after approval, got {decision_data['seller_verification_status']}"
        )
    _format_step(
        step,
        "POST",
        path,
        resp.status_code,
        f"seller_status={decision_data['seller_verification_status']}",
        verbose=verbose,
    )

    step += 1
    path = "/api/v1/seller/opening-hours"
    resp = await client.put(
        path,
        headers=seller_headers,
        json={
            "slots": [
                {"day_of_week": dow, "open_time": "08:00:00", "close_time": "22:00:00"}
                for dow in range(7)
            ]
        },
    )
    hours_data = _assert_status(step, "PUT", path, resp, 200)
    _format_step(step, "PUT", path, resp.status_code, f"slots={len(hours_data['slots'])}", verbose=verbose)

    step += 1
    path = "/api/v1/seller/service-areas"
    resp = await client.put(
        path,
        headers=seller_headers,
        json={"areas": [{"area_id": area_id, "delivery_fee_override_pkr": "40.00"}]},
    )
    service_areas_data = _assert_status(step, "PUT", path, resp, 200)
    _format_step(step, "PUT", path, resp.status_code, f"areas={len(service_areas_data['areas'])}", verbose=verbose)

    step += 1
    path = "/api/v1/seller/categories"
    resp = await client.post(
        path,
        headers=seller_headers,
        json={"name_en": "Fresh Vegetables", "name_ur": "تازہ سبزیاں", "display_order": 1},
    )
    cat_data = _assert_status(step, "POST", path, resp, 201)
    seller_category_id = cat_data["id"]
    _format_step(step, "POST", path, resp.status_code, f"category_id={seller_category_id}", verbose=verbose)

    step += 1
    path = "/api/v1/seller/listings"
    resp = await client.post(
        path,
        headers=seller_headers,
        json={
            "seller_category_id": seller_category_id,
            "title_en": "Red Tomatoes",
            "title_ur": "لال ٹماٹر",
            "description_en": "Farm-fresh red tomatoes",
            "price_pkr": "120.00",
            "unit_type": "kg",
            "stock_mode": "NUMERICAL",
            "stock_qty": "10.000",
            "seller_is_available": True,
        },
    )
    listing_resp = _assert_status(step, "POST", path, resp, 201)
    listing = listing_resp["listing"]
    listing_id = listing["id"]
    _format_step(
        step,
        "POST",
        path,
        resp.status_code,
        f"listing_id={listing_id}, stock_qty={listing['stock_qty']}",
        verbose=verbose,
    )

    # =========================================================================
    # Stage 3: Customer Discovery -> Checkout -> Fulfilment -> Verified Review
    # =========================================================================
    step += 1
    path = "/api/v1/discovery/shops"
    resp = await client.get(path, params=discovery_params)
    post_setup_shops = _assert_status(step, "GET", path, resp, 200)
    matched_shop = next(
        (s for s in post_setup_shops.get("items", []) if s["seller_id"] == seller_id),
        None,
    )
    if matched_shop is None or not matched_shop["is_currently_open"]:
        raise DemoStepError(f"Approved open shop {seller_id} not visible in discovery.")
    _format_step(
        step,
        "GET",
        path,
        resp.status_code,
        f"shop_found=True, is_currently_open={matched_shop['is_currently_open']}",
        verbose=verbose,
    )

    step += 1
    path = f"/api/v1/discovery/shops/{seller_id}"
    resp = await client.get(path)
    shop_detail = _assert_status(step, "GET", path, resp, 200)
    _format_step(
        step,
        "GET",
        path,
        resp.status_code,
        f"shop={shop_detail['shop_name_en']}, open={shop_detail['is_currently_open']}",
        verbose=verbose,
    )

    step += 1
    path = f"/api/v1/discovery/shops/{seller_id}/listings"
    resp = await client.get(path)
    shop_listings = _assert_status(step, "GET", path, resp, 200)
    if not any(item["id"] == listing_id for item in shop_listings.get("items", [])):
        raise DemoStepError(f"Listing {listing_id} not found in shop listings.")
    _format_step(step, "GET", path, resp.status_code, f"listings={shop_listings.get('total', 0)}", verbose=verbose)

    step += 1
    path = "/api/v1/auth/me"
    resp = await client.get(path, headers=customer_headers)
    customer_me = _assert_status(step, "GET", path, resp, 200)
    _format_step(step, "GET", path, resp.status_code, f"customer_user_id={customer_me['user_id']}", verbose=verbose)

    step += 1
    path = "/api/v1/account/addresses"
    resp = await client.post(
        path,
        headers=customer_headers,
        json={
            "city_id": city_id,
            "area_id": area_id,
            "label": "Home",
            "street_address": "House 45, Street 3, Faisalabad",
            "landmark": "Near Main Park",
            "lat": area_lat,
            "lng": area_lng,
            "is_default": True,
        },
    )
    address_data = _assert_status(step, "POST", path, resp, 201)
    address_id = address_data["id"]
    _format_step(step, "POST", path, resp.status_code, f"address_id={address_id}", verbose=verbose)

    step += 1
    path = "/api/v1/cart/items"
    resp = await client.put(
        path,
        headers=customer_headers,
        json={
            "listing_id": listing_id,
            "quantity": "2.000",
            "fulfilment_type": "DELIVERY",
        },
    )
    cart_data = _assert_status(step, "PUT", path, resp, 200)
    _format_step(
        step,
        "PUT",
        path,
        resp.status_code,
        f"items={len(cart_data['items'])}, subtotal_pkr={cart_data['items_subtotal_pkr']}",
        verbose=verbose,
    )

    step += 1
    path = "/api/v1/orders"
    idempotency_key = f"demo-order-{uuid.uuid4()}"
    resp = await client.post(
        path,
        headers={**customer_headers, "Idempotency-Key": idempotency_key},
        json={
            "seller_id": seller_id,
            "fulfilment_type": "DELIVERY",
            "schedule_type": "IMMEDIATE",
            "delivery_address_id": address_id,
            "contact_phone": "+923001234567",
            "unavailable_pref": "ASK_ME_FIRST",
            "items": [{"listing_id": listing_id, "quantity": "2.000"}],
        },
    )
    order_data = _assert_status(step, "POST", path, resp, 201)
    order_id = order_data["id"]
    total_cod_due_pkr = str(Decimal(str(order_data["total_cod_due_pkr"])).quantize(Decimal("0.01")))
    _format_step(
        step,
        "POST",
        path,
        resp.status_code,
        f"order_number={order_data['order_number']}, status={order_data['order_status']}, cod_pkr={total_cod_due_pkr}",
        verbose=verbose,
    )

    step += 1
    path = f"/api/v1/seller/orders/{order_id}/accept"
    resp = await client.post(path, headers=seller_headers, json={"eta_minutes": 35})
    accepted_data = _assert_status(step, "POST", path, resp, 200)
    _format_step(step, "POST", path, resp.status_code, f"status={accepted_data['order_status']}", verbose=verbose)

    step += 1
    path = f"/api/v1/seller/orders/{order_id}/start-preparing"
    resp = await client.post(path, headers=seller_headers)
    preparing_data = _assert_status(step, "POST", path, resp, 200)
    _format_step(step, "POST", path, resp.status_code, f"status={preparing_data['order_status']}", verbose=verbose)

    step += 1
    path = f"/api/v1/seller/orders/{order_id}/dispatch"
    resp = await client.post(path, headers=seller_headers, json={})
    dispatched_data = _assert_status(step, "POST", path, resp, 200)
    _format_step(step, "POST", path, resp.status_code, f"status={dispatched_data['order_status']}", verbose=verbose)

    step += 1
    path = f"/api/v1/seller/orders/{order_id}/handover"
    resp = await client.post(
        path,
        headers=seller_headers,
        json={
            "cash_received": True,
            "collected_cash_pkr": total_cod_due_pkr,
        },
    )
    handover_data = _assert_status(step, "POST", path, resp, 200)
    _format_step(
        step,
        "POST",
        path,
        resp.status_code,
        f"status={handover_data['order_status']}, cash_pkr={total_cod_due_pkr}",
        verbose=verbose,
    )

    step += 1
    path = f"/api/v1/orders/{order_id}/confirm-received"
    resp = await client.post(path, headers=customer_headers)
    completed_data = _assert_status(step, "POST", path, resp, 200)
    if completed_data["order_status"] != "COMPLETED":
        raise DemoStepError(f"Expected COMPLETED, got {completed_data['order_status']}")
    _format_step(step, "POST", path, resp.status_code, f"status={completed_data['order_status']}", verbose=verbose)

    step += 1
    path = f"/api/v1/orders/{order_id}/review"
    resp = await client.post(
        path,
        headers=customer_headers,
        json={
            "rating": 5,
            "comment_text": "Fresh tomatoes and prompt COD delivery.",
        },
    )
    review_data = _assert_status(step, "POST", path, resp, 201)
    _format_step(
        step,
        "POST",
        path,
        resp.status_code,
        f"review_id={review_data['id']}, rating={review_data['rating']}",
        verbose=verbose,
    )

    return {
        "steps_completed": step,
        "city_id": city_id,
        "area_id": area_id,
        "seller_user_id": seller_me["user_id"],
        "customer_user_id": customer_me["user_id"],
        "seller_id": seller_id,
        "verification_request_id": verification_request_id,
        "seller_category_id": seller_category_id,
        "listing_id": listing_id,
        "address_id": address_id,
        "order_id": order_id,
        "order_number": order_data["order_number"],
        "total_cod_due_pkr": total_cod_due_pkr,
        "final_order_status": completed_data["order_status"],
        "review_id": review_data["id"],
        "review_rating": review_data["rating"],
    }


def configure_demo_app_overrides(
    app: Any,
    *,
    session: AsyncSession,
    jwks_client: JWKSClient,
    now_utc: datetime = DEMO_NOW_UTC,
) -> None:
    """Attach rollback DB session, pinned clock, mock JWKS, and mock Storage signers."""
    app.state.jwks_client = jwks_client

    async def _override_get_db() -> AsyncIterator[AsyncSession]:
        yield session

    def _pinned_now() -> datetime:
        return now_utc

    def _mock_upload_signer() -> Any:
        async def _creator(storage_path: str, _settings: Settings) -> SignedUploadUrlResult:
            return SignedUploadUrlResult(
                bucket=VERIFICATION_DOCS_BUCKET,
                storage_path=storage_path,
                upload_url=f"https://demo-storage.local/upload/{VERIFICATION_DOCS_BUCKET}/{storage_path}",
                token="demo-upload-token",
                expires_in_seconds=SIGNED_UPLOAD_EXPIRES_SECONDS,
            )

        return _creator

    def _mock_download_signer() -> Any:
        async def _signer(bucket: str, storage_path: str) -> str:
            return f"https://demo-storage.local/download/{bucket}/{storage_path}?token=demo"

        return _signer

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[seller_router.get_signed_upload_url_creator] = _mock_upload_signer
    app.dependency_overrides[api_deps.get_download_url_signer] = _mock_download_signer
    for router_mod in (
        discovery_router,
        cart_router,
        orders_router,
        seller_orders_router,
        disputes_router,
        admin_ops,
        admin_catalogue,
        admin_governance,
        notifications_router,
    ):
        app.dependency_overrides[router_mod.get_utc_now] = _pinned_now


async def run_asgi_demo(*, verbose: bool = True) -> dict[str, Any]:
    """Run the 3-stage demo against ASGI with full outer-transaction rollback."""
    limiter.reset()
    settings = get_settings()
    engine = create_db_engine(settings)
    auth = _EphemeralES256Auth(settings)
    jwks_client = auth.make_jwks_client()

    admin_uid = uuid.uuid4()
    seller_uid = uuid.uuid4()
    customer_uid = uuid.uuid4()

    admin_token = auth.mint_token(user_id=admin_uid, email=f"demo-admin-{admin_uid.hex[:8]}@sabziwala.pk")
    seller_token = auth.mint_token(user_id=seller_uid, email=f"demo-seller-{seller_uid.hex[:8]}@sabziwala.pk")
    customer_token = auth.mint_token(user_id=customer_uid, email=f"demo-customer-{customer_uid.hex[:8]}@sabziwala.pk")

    try:
        async with engine.connect() as conn:
            outer_tx = await conn.begin()
            session = AsyncSession(
                bind=conn,
                expire_on_commit=False,
                join_transaction_mode="create_savepoint",
            )
            try:
                async with session.begin():
                    await seed_super_admin_in_session(
                        session,
                        user_id=admin_uid,
                        email=f"demo-admin-{admin_uid.hex[:8]}@sabziwala.pk",
                        full_name="Demo Super Admin",
                        now_utc=DEMO_NOW_UTC,
                    )

                app = create_app()
                configure_demo_app_overrides(
                    app,
                    session=session,
                    jwks_client=jwks_client,
                    now_utc=DEMO_NOW_UTC,
                )

                transport = httpx.ASGITransport(app=app)
                async with httpx.AsyncClient(transport=transport, base_url="http://demo.test") as client:
                    summary = await run_demo_flow(
                        client,
                        seller_headers={"Authorization": f"Bearer {seller_token}"},
                        admin_headers={"Authorization": f"Bearer {admin_token}"},
                        customer_headers={"Authorization": f"Bearer {customer_token}"},
                        verbose=verbose,
                    )
                if verbose:
                    print(
                        f"DEMO COMPLETE ({summary['steps_completed']} steps): "
                        f"order={summary['order_number']} status={summary['final_order_status']} "
                        f"rating={summary['review_rating']}/5 | rolling back DB transaction (0 rows persisted)."
                    )
                return summary
            finally:
                await session.close()
                await outer_tx.rollback()
    finally:
        await engine.dispose()


async def run_live_demo(
    *,
    base_url: str,
    seller_token: str,
    admin_token: str,
    customer_token: str,
    verbose: bool = True,
) -> dict[str, Any]:
    """Run the 3-stage demo against a live HTTP server."""
    async with httpx.AsyncClient(base_url=base_url.rstrip("/"), timeout=30.0) as client:
        summary = await run_demo_flow(
            client,
            seller_headers={"Authorization": f"Bearer {seller_token}"},
            admin_headers={"Authorization": f"Bearer {admin_token}"},
            customer_headers={"Authorization": f"Bearer {customer_token}"},
            verbose=verbose,
        )
    if verbose:
        print(
            f"LIVE DEMO COMPLETE ({summary['steps_completed']} steps): "
            f"order={summary['order_number']} status={summary['final_order_status']} "
            f"rating={summary['review_rating']}/5"
        )
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run the 3-stage Sabzi Wala backend demo (ASGI rollback mode by default)."
    )
    parser.add_argument(
        "--base-url",
        default=None,
        help="Optional live API base URL (e.g. http://127.0.0.1:8000). Omit for ASGI rollback mode.",
    )
    parser.add_argument("--seller-token", default=None, help="Bearer JWT for seller (required with --base-url).")
    parser.add_argument("--admin-token", default=None, help="Bearer JWT for admin (required with --base-url).")
    parser.add_argument("--customer-token", default=None, help="Bearer JWT for customer (required with --base-url).")
    args = parser.parse_args(argv)

    if args.base_url:
        if not (args.seller_token and args.admin_token and args.customer_token):
            parser.error("--seller-token, --admin-token, and --customer-token are required with --base-url.")

    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

    try:
        if args.base_url:
            asyncio.run(
                run_live_demo(
                    base_url=args.base_url,
                    seller_token=args.seller_token,
                    admin_token=args.admin_token,
                    customer_token=args.customer_token,
                    verbose=True,
                )
            )
        else:
            asyncio.run(run_asgi_demo(verbose=True))
    except Exception as exc:
        print(f"DEMO FAILED: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
