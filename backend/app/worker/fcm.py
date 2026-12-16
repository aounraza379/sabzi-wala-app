"""FCM HTTP v1 push notification sender (`06` §11.3).

Uses `httpx.AsyncClient` with bounded timeouts (`connect <= 2s`, `read <= 5s`) and
Google OAuth2 `RS256` service-account JWT exchange via `PyJWT[crypto]`.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, Literal, Protocol

import httpx
import jwt

logger = logging.getLogger(__name__)

FCMDeliveryStatus = Literal["SENT", "INVALID_TOKEN", "RETRYABLE"]

FCM_HTTP_TIMEOUT = httpx.Timeout(5.0, connect=2.0, read=5.0)
FCM_SCOPE = "https://www.googleapis.com/auth/firebase.messaging"
DEFAULT_TOKEN_URI = "https://oauth2.googleapis.com/token"
_ERROR_MAX_LEN = 500


class FCMSender(Protocol):
    """Protocol for injectable FCM delivery implementations (production or test mock)."""

    async def send(
        self,
        *,
        fcm_token: str,
        title: str,
        body: str,
        data: dict[str, str],
    ) -> tuple[FCMDeliveryStatus, str | None]:
        """Deliver one push message and classify result as SENT, INVALID_TOKEN, or RETRYABLE."""
        ...


def _truncate_error(msg: str) -> str:
    cleaned = msg.replace("\x00", "").strip()
    if len(cleaned) > _ERROR_MAX_LEN:
        return cleaned[: _ERROR_MAX_LEN - 3] + "..."
    return cleaned


def build_fcm_data_payload(
    outbox_row: Mapping[str, Any],
) -> tuple[str, str, dict[str, str]]:
    """Build `(title, body, data)` for FCM HTTP v1 with client-deduplication keys."""
    raw_payload = outbox_row.get("payload_json")
    if isinstance(raw_payload, str):
        try:
            payload: dict[str, Any] = json.loads(raw_payload)
        except json.JSONDecodeError:
            payload = {}
    elif isinstance(raw_payload, Mapping):
        payload = dict(raw_payload)
    else:
        payload = {}

    title_en = str(payload.get("title_en") or "")
    title_ur = str(payload.get("title_ur") or "")
    body_en = str(payload.get("body_en") or "")
    body_ur = str(payload.get("body_ur") or "")
    deep_link_route = str(payload.get("deep_link_route") or "")

    data: dict[str, str] = {
        "notification_id": str(outbox_row["notification_id"]),
        "idempotency_key": str(outbox_row["idempotency_key"]),
        "target_role": str(outbox_row["target_role"]),
        "deep_link_route": deep_link_route,
        "title_en": title_en,
        "title_ur": title_ur,
        "body_en": body_en,
        "body_ur": body_ur,
    }
    if payload.get("order_id") is not None:
        data["order_id"] = str(payload["order_id"])
    if payload.get("event_type") is not None:
        data["event_type"] = str(payload["event_type"])

    title = title_en or title_ur or "Sabzi Wala"
    body = body_en or body_ur or ""
    return title, body, data


def classify_fcm_http_response(
    status_code: int,
    body_text: str,
) -> tuple[FCMDeliveryStatus, str | None]:
    """Classify an FCM HTTP v1 response into SENT, INVALID_TOKEN, or RETRYABLE."""
    if 200 <= status_code < 300:
        return "SENT", None

    error_code: str | None = None
    error_status: str | None = None
    error_message: str = body_text

    try:
        parsed = json.loads(body_text) if body_text else {}
    except json.JSONDecodeError:
        parsed = {}

    if isinstance(parsed, dict):
        err_obj = parsed.get("error")
        if isinstance(err_obj, dict):
            error_status = str(err_obj.get("status") or "")
            error_message = str(err_obj.get("message") or body_text)
            details = err_obj.get("details")
            if isinstance(details, list):
                for item in details:
                    if isinstance(item, dict) and item.get("errorCode"):
                        error_code = str(item["errorCode"])
                        break

    summary = _truncate_error(
        f"FCM HTTP {status_code} status={error_status or ''} code={error_code or ''} {error_message}"
    )

    # UNREGISTERED token (usually HTTP 404 NOT_FOUND with details[].errorCode == UNREGISTERED)
    if error_code == "UNREGISTERED" or error_status == "UNREGISTERED":
        return "INVALID_TOKEN", summary

    # Invalid registration token (usually HTTP 400 INVALID_ARGUMENT)
    lower_msg = error_message.lower()
    if status_code == 400 and (
        error_code == "INVALID_ARGUMENT" or error_status == "INVALID_ARGUMENT"
    ):
        if any(
            marker in lower_msg
            for marker in (
                "registration token",
                "invalid registration",
                "not a valid fcm",
                "requested entity was not found",
                "unregistered",
            )
        ):
            return "INVALID_TOKEN", summary

    # Everything else (429, 5xx, 401/403, 404 without UNREGISTERED, other 4xx) is retryable
    return "RETRYABLE", summary


class FCMHttpV1Sender:
    """Production FCM HTTP v1 sender using service-account RS256 OAuth2 JWTs."""

    def __init__(
        self,
        *,
        project_id: str | None,
        credentials_path: str | None,
        http_client: httpx.AsyncClient | None = None,
        time_fn: Callable[[], float] | None = None,
    ) -> None:
        self._project_id = (project_id or "").strip() or None
        self._credentials_path = (credentials_path or "").strip() or None
        self._owns_client = http_client is None
        self._client: httpx.AsyncClient | None = http_client
        self._time_fn = time_fn or time.time

        self._sa_info: dict[str, Any] | None = None
        self._access_token: str | None = None
        self._access_token_expires_at: float = 0.0

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=FCM_HTTP_TIMEOUT)
        return self._client

    async def aclose(self) -> None:
        if self._owns_client and self._client is not None:
            await self._client.aclose()
            self._client = None

    def _load_service_account(self) -> dict[str, Any]:
        if self._sa_info is not None:
            return self._sa_info
        if not self._credentials_path:
            raise RuntimeError("GOOGLE_APPLICATION_CREDENTIALS is not configured.")
        raw = Path(self._credentials_path).read_text(encoding="utf-8")
        info = json.loads(raw)
        if not isinstance(info, dict) or "client_email" not in info or "private_key" not in info:
            raise RuntimeError("Invalid Google service account JSON credentials.")
        self._sa_info = info
        return info

    async def _get_access_token(self) -> str:
        now = self._time_fn()
        if self._access_token and now < (self._access_token_expires_at - 60.0):
            return self._access_token

        sa = self._load_service_account()
        token_uri = str(sa.get("token_uri") or DEFAULT_TOKEN_URI)
        iat = int(now)
        exp = iat + 3600
        claims = {
            "iss": sa["client_email"],
            "scope": FCM_SCOPE,
            "aud": token_uri,
            "iat": iat,
            "exp": exp,
        }
        assertion = jwt.encode(claims, sa["private_key"], algorithm="RS256")
        if isinstance(assertion, bytes):
            assertion = assertion.decode("ascii")

        client = self._get_client()
        resp = await client.post(
            token_uri,
            data={
                "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                "assertion": assertion,
            },
            timeout=FCM_HTTP_TIMEOUT,
        )
        resp.raise_for_status()
        token_data = resp.json()
        access_token = str(token_data["access_token"])
        expires_in = int(token_data.get("expires_in", 3600))
        self._access_token = access_token
        self._access_token_expires_at = now + expires_in
        return access_token

    async def send(
        self,
        *,
        fcm_token: str,
        title: str,
        body: str,
        data: dict[str, str],
    ) -> tuple[FCMDeliveryStatus, str | None]:
        if not self._project_id or not self._credentials_path:
            return "RETRYABLE", "FCM_NOT_CONFIGURED"

        try:
            access_token = await self._get_access_token()
            url = f"https://fcm.googleapis.com/v1/projects/{self._project_id}/messages:send"
            payload = {
                "message": {
                    "token": fcm_token,
                    "notification": {
                        "title": title,
                        "body": body,
                    },
                    "data": data,
                }
            }
            client = self._get_client()
            resp = await client.post(
                url,
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Content-Type": "application/json",
                },
                json=payload,
                timeout=FCM_HTTP_TIMEOUT,
            )
            if resp.status_code == 401:
                self._access_token = None
                self._access_token_expires_at = 0.0
            return classify_fcm_http_response(resp.status_code, resp.text)
        except (httpx.TimeoutException, httpx.NetworkError, httpx.HTTPError) as exc:
            return "RETRYABLE", _truncate_error(f"{type(exc).__name__}: {exc}")
        except Exception as exc:
            return "RETRYABLE", _truncate_error(f"{type(exc).__name__}: {exc}")
