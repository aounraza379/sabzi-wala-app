"""Supabase Storage signed upload URL helper for private verification documents (`06` §5)."""

from __future__ import annotations

import logging
import re
import uuid
from dataclasses import dataclass

import httpx

from app.core.config import Settings, get_settings
from app.core.errors import AppError

logger = logging.getLogger("sabziwala.storage")

VERIFICATION_DOCS_BUCKET = "verification-docs"
DISPUTE_EVIDENCE_BUCKET = "dispute-evidence"
SHOP_IMAGES_BUCKET = "shop-images"
ALLOWED_DOWNLOAD_BUCKETS: frozenset[str] = frozenset(
    {VERIFICATION_DOCS_BUCKET, DISPUTE_EVIDENCE_BUCKET}
)
_SAFE_STORAGE_SEGMENT_RE = re.compile(r"^[A-Za-z0-9._-]+$")
MAX_VERIFICATION_DOC_BYTES = 2 * 1024 * 1024  # 2 MiB (2,097,152 bytes)
MAX_DISPUTE_EVIDENCE_BYTES = 5 * 1024 * 1024  # 5 MiB (5,242,880 bytes)
SIGNED_UPLOAD_EXPIRES_SECONDS = 300
SIGNED_DOWNLOAD_EXPIRES_SECONDS = 300
ALLOWED_VERIFICATION_MIME_TYPES: dict[str, str] = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
}
ALLOWED_DISPUTE_EVIDENCE_MIME_TYPES: dict[str, str] = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
    "application/pdf": "pdf",
}


@dataclass(frozen=True, slots=True)
class SignedUploadUrlResult:
    """Result returned by Supabase Storage signed upload URL generation."""

    bucket: str
    storage_path: str
    upload_url: str
    token: str | None
    expires_in_seconds: int


def validate_verification_doc_meta(mime_type: str, file_size_bytes: int) -> str:
    """Validate verification document MIME type and size; return normalized MIME type."""
    normalized_mime = mime_type.strip().lower()
    if normalized_mime not in ALLOWED_VERIFICATION_MIME_TYPES:
        raise AppError(
            413,
            "UNSUPPORTED_MEDIA_TYPE",
            "Unsupported media type. Allowed types: image/jpeg, image/png, image/webp.",
            details={
                "mime_type": normalized_mime,
                "allowed_mime_types": sorted(ALLOWED_VERIFICATION_MIME_TYPES.keys()),
            },
        )
    if file_size_bytes <= 0:
        raise AppError(
            422,
            "VALIDATION_ERROR",
            "file_size_bytes must be greater than 0.",
            details={"file_size_bytes": file_size_bytes},
        )
    if file_size_bytes > MAX_VERIFICATION_DOC_BYTES:
        raise AppError(
            413,
            "FILE_TOO_LARGE",
            "Verification document exceeds the maximum allowed size of 2 MB.",
            details={
                "file_size_bytes": file_size_bytes,
                "max_bytes": MAX_VERIFICATION_DOC_BYTES,
            },
        )
    return normalized_mime


def build_verification_doc_path(user_id: uuid.UUID, doc_type: str, mime_type: str) -> str:
    """Build deterministic private bucket object path scoped to `sellers/{user_id}/...`."""
    normalized_mime = mime_type.strip().lower()
    ext = ALLOWED_VERIFICATION_MIME_TYPES[normalized_mime]
    return f"sellers/{user_id}/{doc_type.lower()}/{uuid.uuid4()}.{ext}"


def validate_owned_verification_path(user_id: uuid.UUID, storage_path: str) -> str:
    """Ensure a submitted verification document storage_path is scoped to the caller."""
    cleaned = storage_path.strip()
    expected_prefix = f"sellers/{user_id}/"
    if (
        not cleaned.startswith(expected_prefix)
        or len(cleaned) <= len(expected_prefix)
        or ".." in cleaned
        or "\\" in cleaned
    ):
        raise AppError(
            422,
            "VALIDATION_ERROR",
            "Invalid verification document storage_path.",
            details={"storage_path": cleaned},
        )
    return cleaned


def _resolve_signed_url(base_url: str, raw_url: str) -> str:
    """Resolve relative Supabase Storage signed URLs against the project base URL."""
    stripped = raw_url.strip()
    if stripped.startswith(("http://", "https://")):
        return stripped
    if stripped.startswith("/storage/v1/"):
        return f"{base_url}{stripped}"
    if stripped.startswith("/"):
        return f"{base_url}/storage/v1{stripped}"
    return f"{base_url}/storage/v1/{stripped}"


async def _create_signed_upload_url(
    *,
    bucket: str,
    storage_path: str,
    settings: Settings,
    http_client: httpx.AsyncClient | None = None,
) -> SignedUploadUrlResult:
    """Request a 5-minute signed upload URL from Supabase Storage using the service-role key."""
    base_url = (settings.SUPABASE_URL or "").strip().rstrip("/")
    service_key = (settings.SUPABASE_SERVICE_ROLE_KEY or "").strip()
    if not base_url or not service_key:
        raise AppError(
            500,
            "INTERNAL_ERROR",
            "Storage signing is not configured on this server.",
        )

    endpoint = f"{base_url}/storage/v1/object/upload/sign/{bucket}/{storage_path}"
    headers = {
        "apikey": service_key,
        "Authorization": f"Bearer {service_key}",
        "x-upsert": "false",
    }

    try:
        if http_client is not None:
            resp = await http_client.post(endpoint, headers=headers)
        else:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(endpoint, headers=headers)
    except httpx.HTTPError as exc:
        logger.warning("Supabase Storage signed upload URL request failed: %s", exc)
        raise AppError(
            500,
            "INTERNAL_ERROR",
            "Failed to generate signed upload URL.",
        ) from exc

    if resp.status_code < 200 or resp.status_code >= 300:
        logger.warning(
            "Supabase Storage signed upload URL returned HTTP %s",
            resp.status_code,
        )
        raise AppError(
            500,
            "INTERNAL_ERROR",
            "Failed to generate signed upload URL.",
        )

    try:
        payload = resp.json()
    except ValueError as exc:
        raise AppError(
            500,
            "INTERNAL_ERROR",
            "Invalid response from storage service.",
        ) from exc

    raw_url = payload.get("url") or payload.get("signedURL")
    if not isinstance(raw_url, str) or not raw_url.strip():
        raise AppError(
            500,
            "INTERNAL_ERROR",
            "Storage service response missing signed URL.",
        )

    token = payload.get("token")
    resolved_url = _resolve_signed_url(base_url, raw_url)
    return SignedUploadUrlResult(
        bucket=bucket,
        storage_path=storage_path,
        upload_url=resolved_url,
        token=token if isinstance(token, str) else None,
        expires_in_seconds=SIGNED_UPLOAD_EXPIRES_SECONDS,
    )


async def create_signed_verification_upload_url(
    *,
    storage_path: str,
    settings: Settings,
    http_client: httpx.AsyncClient | None = None,
) -> SignedUploadUrlResult:
    """Request a 5-minute signed upload URL in the private verification-docs bucket."""
    return await _create_signed_upload_url(
        bucket=VERIFICATION_DOCS_BUCKET,
        storage_path=storage_path,
        settings=settings,
        http_client=http_client,
    )


def build_shop_image_path(user_id: uuid.UUID, mime_type: str) -> str:
    """Build deterministic public bucket object path scoped to `shops/{user_id}/{uuid}.{ext}`."""
    normalized_mime = mime_type.strip().lower()
    ext = ALLOWED_VERIFICATION_MIME_TYPES[normalized_mime]
    return f"shops/{user_id}/{uuid.uuid4()}.{ext}"


def validate_owned_shop_image_path(user_id: uuid.UUID, storage_path: str) -> str:
    """Ensure a submitted shop image storage_path is safe and strictly scoped to `shops/{user_id}/{filename}`."""
    cleaned = storage_path.strip()
    if not is_safe_storage_path(cleaned):
        raise AppError(
            422,
            "VALIDATION_ERROR",
            "Invalid shop image storage_path.",
            details={"storage_path": cleaned},
        )
    parts = cleaned.split("/")
    if len(parts) != 3 or parts[0] != "shops" or parts[1] != str(user_id):
        raise AppError(
            422,
            "VALIDATION_ERROR",
            "Shop image storage_path must belong to the authenticated seller.",
            details={"storage_path": cleaned},
        )
    return cleaned


async def create_signed_shop_image_upload_url(
    *,
    storage_path: str,
    settings: Settings,
    http_client: httpx.AsyncClient | None = None,
) -> SignedUploadUrlResult:
    """Request a 5-minute signed upload URL in the public shop-images bucket."""
    return await _create_signed_upload_url(
        bucket=SHOP_IMAGES_BUCKET,
        storage_path=storage_path,
        settings=settings,
        http_client=http_client,
    )


def build_public_shop_image_url(
    storage_path: str | None,
    settings: Settings | None = None,
) -> str | None:
    """Build public Supabase Storage URL for a safe `shop-images` storage_path, or None."""
    if storage_path is None:
        return None
    cleaned = storage_path.strip()
    if not cleaned or not is_safe_storage_path(cleaned):
        return None
    cfg = settings if settings is not None else get_settings()
    base_url = (cfg.SUPABASE_URL or "").strip().rstrip("/")
    if not base_url:
        return None
    return f"{base_url}/storage/v1/object/public/{SHOP_IMAGES_BUCKET}/{cleaned}"


def validate_dispute_evidence_meta(mime_type: str, file_size_bytes: int) -> str:
    """Validate dispute evidence MIME type and size (<= 5 MB); return normalized MIME type."""
    normalized_mime = mime_type.strip().lower()
    if normalized_mime not in ALLOWED_DISPUTE_EVIDENCE_MIME_TYPES:
        raise AppError(
            413,
            "UNSUPPORTED_MEDIA_TYPE",
            "Unsupported media type. Allowed types: image/jpeg, image/png, image/webp, application/pdf.",
            details={
                "mime_type": normalized_mime,
                "allowed_mime_types": sorted(ALLOWED_DISPUTE_EVIDENCE_MIME_TYPES.keys()),
            },
        )
    if file_size_bytes <= 0:
        raise AppError(
            422,
            "VALIDATION_ERROR",
            "file_size_bytes must be greater than 0.",
            details={"file_size_bytes": file_size_bytes},
        )
    if file_size_bytes > MAX_DISPUTE_EVIDENCE_BYTES:
        raise AppError(
            413,
            "FILE_TOO_LARGE",
            "Dispute evidence file exceeds the maximum allowed size of 5 MB.",
            details={
                "file_size_bytes": file_size_bytes,
                "max_bytes": MAX_DISPUTE_EVIDENCE_BYTES,
            },
        )
    return normalized_mime


def build_dispute_evidence_path(
    user_id: uuid.UUID,
    mime_type: str,
    order_id: uuid.UUID | None = None,
) -> str:
    """Build deterministic private dispute-evidence object path scoped to the caller."""
    normalized_mime = mime_type.strip().lower()
    ext = ALLOWED_DISPUTE_EVIDENCE_MIME_TYPES[normalized_mime]
    if order_id is not None:
        return f"orders/{order_id}/{user_id}/{uuid.uuid4()}.{ext}"
    return f"disputes/{user_id}/{uuid.uuid4()}.{ext}"


def validate_owned_dispute_evidence_path(
    user_id: uuid.UUID,
    storage_path: str,
    *,
    order_id: uuid.UUID | None = None,
) -> str:
    """Ensure a submitted dispute evidence storage_path is safe and scoped to the caller.

    Accepts:
      - ``disputes/{user_id}/{filename}``
      - ``orders/{order_id}/{user_id}/{filename}`` (when ``order_id`` matches)
    Prevents path traversal and cross-user/cross-order storage path theft.
    """
    cleaned = storage_path.strip()
    if not is_safe_storage_path(cleaned):
        raise AppError(
            422,
            "VALIDATION_ERROR",
            "Invalid dispute evidence storage_path.",
            details={"storage_path": cleaned},
        )

    parts = cleaned.split("/")
    user_str = str(user_id)
    valid_disputes_path = len(parts) == 3 and parts[0] == "disputes" and parts[1] == user_str
    valid_orders_path = (
        order_id is not None
        and len(parts) == 4
        and parts[0] == "orders"
        and parts[1] == str(order_id)
        and parts[2] == user_str
    )
    if not (valid_disputes_path or valid_orders_path):
        raise AppError(
            422,
            "VALIDATION_ERROR",
            "Dispute evidence storage_path must belong to the authenticated caller.",
            details={"storage_path": cleaned},
        )
    return cleaned


async def create_signed_dispute_evidence_upload_url(
    *,
    storage_path: str,
    settings: Settings,
    http_client: httpx.AsyncClient | None = None,
) -> SignedUploadUrlResult:
    """Request a 5-minute signed upload URL in the private dispute-evidence bucket."""
    return await _create_signed_upload_url(
        bucket=DISPUTE_EVIDENCE_BUCKET,
        storage_path=storage_path,
        settings=settings,
        http_client=http_client,
    )


def is_safe_storage_path(storage_path: str) -> bool:
    """Return True iff every `/`-separated path segment is strictly safe (`^[A-Za-z0-9._-]+$`, no `.` or `..`)."""
    if not storage_path or storage_path.startswith("/") or storage_path.endswith("/"):
        return False
    if "\\" in storage_path:
        return False
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in storage_path):
        return False
    segments = storage_path.split("/")
    for seg in segments:
        if not seg or seg in (".", "..") or not _SAFE_STORAGE_SEGMENT_RE.fullmatch(seg):
            return False
    return True


async def create_signed_download_url(
    *,
    bucket: str,
    storage_path: str,
    settings: Settings | None = None,
    expires_in_seconds: int = SIGNED_DOWNLOAD_EXPIRES_SECONDS,
    http_client: httpx.AsyncClient | None = None,
) -> str | None:
    """Request a short-lived signed download URL from Supabase Storage.

    Returns ``None`` when ``SUPABASE_SERVICE_ROLE_KEY`` / ``SUPABASE_URL`` is unset,
    when the bucket or storage_path fails strict allow-list/segment validation,
    or when signing fails, so order detail views degrade gracefully.
    """
    if bucket not in ALLOWED_DOWNLOAD_BUCKETS:
        logger.warning("Rejected signed download URL request for disallowed bucket: %r", bucket)
        return None
    if not is_safe_storage_path(storage_path):
        logger.warning("Rejected signed download URL request for unsafe storage_path.")
        return None

    cfg = settings if settings is not None else get_settings()
    base_url = (cfg.SUPABASE_URL or "").strip().rstrip("/")
    service_key = (cfg.SUPABASE_SERVICE_ROLE_KEY or "").strip()
    if not base_url or not service_key:
        return None

    endpoint = f"{base_url}/storage/v1/object/sign/{bucket}/{storage_path}"
    headers = {
        "apikey": service_key,
        "Authorization": f"Bearer {service_key}",
    }

    try:
        if http_client is not None:
            resp = await http_client.post(
                endpoint,
                headers=headers,
                json={"expiresIn": expires_in_seconds},
            )
        else:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(
                    endpoint,
                    headers=headers,
                    json={"expiresIn": expires_in_seconds},
                )
    except (httpx.HTTPError, httpx.InvalidURL) as exc:
        logger.warning("Supabase Storage signed download URL request failed: %s", exc)
        return None

    if resp.status_code < 200 or resp.status_code >= 300:
        logger.warning(
            "Supabase Storage signed download URL returned HTTP %s",
            resp.status_code,
        )
        return None

    try:
        payload = resp.json()
    except ValueError:
        return None

    raw_url = payload.get("signedURL") or payload.get("url")
    if not isinstance(raw_url, str) or not raw_url.strip():
        return None

    return _resolve_signed_url(base_url, raw_url)
