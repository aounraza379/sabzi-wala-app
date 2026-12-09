# 06_API_SPECIFICATIONS.md — Sabzi Wala REST API & Background Worker Contracts

**Document Version:** 1.5 (Synced with `05` v1.7 & `04` v2.9 `ADR-TIMER-LOCK-01` Erratum; Reviewed Sections 3.1 & 11.1 Technically Accepted)  
**Status:** `PROPOSED` *(Reviewed Sections 3.1 & 11.1 technically accepted; kept `PROPOSED` pending formal full-document approval)*  
**Base URL Prefix:** `/api/v1`  
**Backend Stack:** Python FastAPI + SQLAlchemy Async + `asyncpg` via Supabase Supavisor Transaction Pooler (`:6543`, `sabziwala_api_role`, `NOBYPASSRLS`)  
**Grounded In:**
- `docs/05_DATABASE_ERD.md` (`v1.7` — `Design Complete — Runtime Integration Tests Pending Migration Execution`)
- `docs/04_TECHNICAL_ARCHITECTURE.md` (`v2.8` Locked Baseline + Erratum `v2.9` Sec 4.6 Technically Accepted)
- `docs/03_PRD_AND_MVP.md` (`v1.2` — Locked Baseline)
- `docs/02_USER_JOURNEYS_AND_ORDER_LIFECYCLE.md` (Locked Baseline)
- `docs/00_EXECUTIVE_BRIEF.md` (Locked Baseline)

---

## 1. Purpose & Engineering Scope Boundary

This specification translates the approved **Sabzi Wala** product lifecycle (`02`, `03`), system architecture (`04` v2.8), and relational schema (`05` v1.6) directly into executable REST API contracts and background-worker execution contracts.

- **No Schema or Architecture Drift:** Every endpoint uses strictly the **37 tables**, **16 `order_status` states**, **7 `payment_status` states**, **7 `delivery_status` states**, **13 `cancellation_reason_code` values**, and **13 timer/monitor register rules** already locked in `04` and `05`.
- **Single Unified Flutter Mobile App + Separate React Admin Web:** Customer and Seller endpoints live under `/api/v1/*` and are consumed by the single Flutter mobile app; switching UI modes in Flutter never alters server permissions. Operational Admin and Super-Admin endpoints under `/api/v1/admin/*` are consumed exclusively by the React Admin Web Dashboard.
- **Scope Tier Tagging:** Every endpoint is tagged explicitly as **`[FYP Mandatory]`**, **`[FYP Stretch]`**, or **`[Phase 2 Seam]`** matching `04` Section 3.

---

## 2. Cross-Cutting Transport, Auth, RLS & Concurrency Contracts

### 2.1 Global HTTP Conventions, Timezones & Pagination
- **Content-Type:** `application/json; charset=utf-8` (direct binary uploads go to signed `Supabase Storage` upload URLs issued by FastAPI, never buffered through FastAPI workers).
- **Timestamps:** All request/response timestamps use **UTC ISO-8601** (`2026-12-04T09:00:00Z`). Shop opening hours, daily vacation dates, and Today/Tomorrow 1-hour delivery slots are evaluated in **`Asia/Karachi`** (`UTC+5`, zero DST) using `cities.timezone`.
- **Money & Quantities:**
  - PKR currency fields (`*_pkr`) are serialized as JSON decimal strings or 2-decimal numbers (`NUMERIC(10,2)` / `NUMERIC(12,4)` for normalized comparison prices); backend arithmetic uses Python `Decimal` with `ROUND_HALF_UP` matching PostgreSQL `ROUND(..., 2)`.
  - Quantities (`quantity`, `stock_qty`) support up to 3 decimal places (`NUMERIC(10,3)`).
- **Pagination Caps (`04` Sec 4.9):**
  - Shop discovery endpoints enforce `limit` (`default=20, min=1, max=20`), `offset` (`default=0, min=0`).
  - Item/catalogue/history/feed endpoints enforce `limit` (`default=30, min=1, max=30`), `offset` (`default=0, min=0`).
  - Standard paginated envelope:
    ```json
    {
      "items": [],
      "total": 0,
      "limit": 20,
      "offset": 0,
      "has_more": false
    }
    ```

### 2.2 Standard Error Envelope & Canonical Error Codes
Every `4xx` / `5xx` error returns a deterministic JSON payload:
```json
{
  "error": {
    "code": "MAX_OPEN_ORDERS_REACHED",
    "message": "You already have 3 open placed orders awaiting seller response.",
    "details": {
      "active_placed_count": 3,
      "max_allowed": 3
    },
    "request_id": "req_9f2a..."
  }
}
```

| HTTP | Canonical `error.code` | Meaning & Typical Trigger |
|---|---|---|
| `400` | `BAD_REQUEST` / `INVALID_IDEMPOTENCY_KEY` | Missing/malformed `Idempotency-Key` or invalid request precondition |
| `401` | `UNAUTHENTICATED` / `TOKEN_EXPIRED` | Missing, malformed, or expired Supabase JWT |
| `403` | `FORBIDDEN_ROLE` | Caller lacks required active `user_roles` entry (`customer`, `seller`, `operational_admin`, `super_admin`) |
| `403` | `RESOURCE_OWNERSHIP_DENIED` | Caller's `user_id` / `seller_id` does not match target resource ownership |
| `403` | `ACCOUNT_ANONYMIZED` | Caller account has been anonymized (`user_profiles.anonymized_at IS NOT NULL`) — deterministic across all protected routes |
| `403` | `ACCOUNT_BANNED` / `ACCOUNT_RESTRICTED` | `user_profiles.is_banned = TRUE` or active `is_restricted = TRUE` (`restriction_until > NOW()` or `NULL`) |
| `403` | `SELLER_NOT_VERIFIED_ACTIVE` | Seller attempting live storefront/order mutation while `verification_status <> 'VERIFIED_ACTIVE'` |
| `404` | `RESOURCE_NOT_FOUND` | Missing or soft-deleted entity (or unauthorized visibility masked cleanly where appropriate) |
| `409` | `CART_SELLER_CONFLICT` | Adding item from Seller B while active cart holds Seller A (`confirm_seller_switch = false`) |
| `409` | `IDEMPOTENCY_CONFLICT` | Same `Idempotency-Key` reused by the same user with a different request payload |
| `409` | `MAX_OPEN_ORDERS_REACHED` | Customer already has `>= 3` orders with `order_status = 'PLACED'` |
| `409` | `INSUFFICIENT_STOCK` / `ITEM_UNAVAILABLE` | Numerical `stock_qty < ordered_qty` or `seller_is_available = FALSE` or `deleted_at IS NOT NULL` at reserve/checkout |
| `409` | `UNRESOLVED_RESERVATIONS_EXIST` | `PATCH /seller/listings/{id}` attempted `stock_mode` change while unresolved `RESERVE`/`RESERVE_ADJUST` rows exist |
| `409` | `INVALID_STATE_TRANSITION` | Order/proposal/dispute is not in an allowed origin state or fails `chk_orders_state_matrix` |
| `409` | `BLOCKED_BY_ACTIVE_SUB_WORKFLOW` | Transition blocked because order is in `MODIFICATION_REQUESTED`, `PREP_CANCEL_REQUESTED`, or `ADMIN_ESCALATED` |
| `409` | `PREP_CANCEL_ALREADY_USED` | Second prep-stage cancellation attempted when `orders.prep_cancel_used = TRUE` |
| `409` | `MISSED_SLOT_MAX_FLAGS_REACHED` | Revised ETA / missed-slot operation blocked because `missed_slot_flag_count >= 2` |
| `409` | `PICKUP_NOSHOW_WINDOW_NOT_MET` | Seller logged `CUS_PICKUP_NO_SHOW` before `MIN(ready_for_pickup_at + 2h, shop_close_time)` |
| `409` | `ISSUE_WINDOW_CLOSED` | Complaint or COD discrepancy submitted after `issue_window_ends_at` (or before handover) |
| `409` | `COD_DISCREPANCY_ALREADY_EXISTS` | Customer submitted `POST /orders/{order_id}/cod-discrepancy` when a `cod_discrepancies` row already exists for `order_id` |
| `409` | `REVIEW_BLOCKED_COMPLAINT_OPEN` | Review submitted while `orders.order_status <> 'COMPLETED'` or `orders.complaint_open = TRUE` |
| `409` | `REVIEW_ALREADY_SUBMITTED` | A `reviews` row already exists for `order_id` (`reviews.order_id UNIQUE`) |
| `409` | `DELETION_BLOCKED_ACTIVE_ORDERS_OR_DISPUTES` | Account deletion blocked; `details.blocking_order_ids` & `blocking_dispute_ids` returned (`AC-1.3`) |
| `413` | `FILE_TOO_LARGE` / `UNSUPPORTED_MEDIA_TYPE` | Private upload exceeds limit (`2 MB` verification / `5 MB` evidence) or disallowed MIME |
| `422` | `VALIDATION_ERROR` | Pydantic field failure, COD handover boolean/amount mismatch, `BELOW_MINIMUM_ORDER_AMOUNT`, `OUTSIDE_DELIVERY_AREA`, `SLOT_CUTOFF_PASSED`, `PICKUP_DISABLED`, `DELIVERY_DISABLED`, `INVALID_WEIGHT_SUM` |
| `429` | `RATE_LIMIT_EXCEEDED` | `slowapi` sliding-window threshold exceeded (`Retry-After` header set) |

### 2.3 Authentication, DB Role & Ownership Boundary (`04` Sec 4.1, `05` Sec 5)
1. **JWT Verification (Zero Service Role Usage):**
   - Protected routes extract `Authorization: Bearer <access_token>`.
   - FastAPI verifies signature (`ES256`/`RS256` via cached Supabase JWKS endpoint `/.well-known/jwks.json`, or legacy HS256 fallback via `GET /auth/v1/user` with `apikey: SUPABASE_ANON_KEY`), validating `exp`, `iss`, `aud`, and `sub` (`user_id: UUID`).
2. **Authoritative DB Role & Status Lookup (Inside Backend DB Session):**
   - Every protected request executes over SQLAlchemy Async (`asyncpg`) connected via Supavisor `:6543` (`prepared_statement_cache_size=0`, `statement_cache_size=0`) as **`sabziwala_api_role`** (`LOGIN`, `NOBYPASSRLS`).
   - FastAPI **never trusts JWT `user_metadata`** for roles; it queries `user_profiles` (`is_banned`, `is_restricted`, `restriction_until`, `anonymized_at`), active `user_roles` (`WHERE revoked_at IS NULL`), and optional `seller_profiles` (`id`, `verification_status`).
   - **Deterministic Anonymized-Account Rejection:** Any caller whose `user_profiles.anonymized_at IS NOT NULL` is deterministically rejected across **all** protected endpoints (`/api/v1/auth/me`, `/account/*`, `/cart/*`, `/orders/*`, `/seller/*`, `/disputes/*`, `/notifications/*`, and `/admin/*`) with **`403 Forbidden` (`error.code = "ACCOUNT_ANONYMIZED"`)** *(evaluated before `is_banned` / `is_restricted`, even if a pre-existing Supabase JWT has not yet expired)*.
3. **Database RLS vs. FastAPI Ownership:**
   - PostgreSQL RLS (`USING (true)` `TO sabziwala_api_role`) + `REVOKE ALL FROM PUBLIC, anon, authenticated` confine database table access strictly to `sabziwala_api_role` and enforce append-only/column-restricted column boundaries (`stock_movements`, `order_item_snapshots`, `notifications`, `moderation_actions`, `dispute_evidence_files`, `order_status_history`, `admin_audit_logs`).
   - **FastAPI enforces row-level caller ownership** on every single endpoint (`customer_id == current_user.id`, `seller_id == current_seller.id`, `admin` role checks).
4. **Admin Matrix Enforcement (`PBD-18`):**
   - `operational_admin` and `super_admin` access `/api/v1/admin/*` exclusively.
   - `INDEFINITE_SUSPENSION`, `PERMANENT_BAN`, bulk Global Product updates, ranking weights, `default_commission_rate_bps`, `default_platform_fee_pkr`, city/area/marketplace-category management, and creating/revoking `operational_admin` users are **strictly `super_admin` only** (`403 FORBIDDEN_ROLE` for `operational_admin`).

### 2.4 Transaction Boundaries, Isolation & Lock Ordering (`04` Sec 4.3–4.4, `05` Sec 4 #24)
- **Explicit Isolation Level:** All transactional mutation engines (order placement, stock reservation, stock restoration, cancellation, modification, handover, verified review, account deletion, timer execution) run under explicit **`READ COMMITTED`** PostgreSQL isolation (`isolation_level="READ COMMITTED"`). `REPEATABLE READ` must **not** be used for lock-first checks (`04` Sec 4.4).
- **Canonical Global Lock Hierarchy (Deadlock-Free Topological Order `1 → 6`):**
  Whenever a single transaction locks multiple entities, FastAPI and the background worker MUST acquire row locks strictly in ascending rank order (`1 < 2 < 3 < 4 < 5 < 6`):
  1. **`user_profiles`** (`WHERE id = :customer_id FOR UPDATE`)
  2. **`seller_profiles`** (`WHERE id = :seller_id FOR SHARE` or `FOR UPDATE`)
  3. **`orders`** (`WHERE id = :order_id FOR UPDATE`)
  4. **`scheduled_jobs`** (`WHERE id = :job_id FOR UPDATE` or pending jobs for `order_id`)
  5. **`seller_listings`** (`WHERE id = ANY(:listing_ids) ORDER BY id ASC FOR SHARE` or `FOR UPDATE`)
  6. **`stock_movements`** (`WHERE id = NEW.reversed_movement_id FOR UPDATE`, acquired automatically inside `BEFORE INSERT` `SECURITY DEFINER` trigger `fn_validate_stock_movement_reversal` owned by `sabziwala_stock_lock_owner`)

- **Lock-Order Consistency Table (All Critical Concurrency Paths):**

  | Workflow | Unlocked Pre-Read (If Any) | Exact Lock Acquisition Sequence | Ranks Used | Serialization / Deadlock Guarantee |
  |---|---|---|---|---|
  | **Checkout (`POST /orders`)** | None | `1. user_profiles (FOR UPDATE)` → `2. seller_profiles (FOR SHARE)` → `5. seller_listings (ORDER BY id ASC FOR SHARE)` | `1 → 2 → 5` | Serializes customer idempotency & 3-`PLACED` cap; shares seller & listing metadata snapshots without blocking parallel checkouts; blocks cleanly against seller deletion (`FOR UPDATE`) & listing edits (`FOR UPDATE`). |
  | **Seller Acceptance (`/accept`)** | None | `3. orders (FOR UPDATE)` → `4. scheduled_jobs (FOR UPDATE, cancel OP01)` → `5. seller_listings (ORDER BY id ASC FOR UPDATE)` | `3 → 4 → 5` | Matches timer worker `3 → 4` order (eliminating AB-BA deadlocks) and orders multiple listings deterministically before decrementing `stock_qty` + inserting `RESERVE`. |
  | **Cancellation / Stock Restoration (`cancel`, `emergency-cancel`, `prep-cancel/resolve`, `dispatch-intercept`)** | None | `3. orders (FOR UPDATE)` → `4. scheduled_jobs (FOR UPDATE, cancel active timers)` → `5. seller_listings (ORDER BY id ASC FOR UPDATE)` → `6. stock_movements (FOR UPDATE via reversal trigger)` | `3 → 4 → 5 → 6` | Strictly preserves `3 → 4 → 5 → 6`; 1-to-1 reversal trigger locks `reversed_movement_id` strictly after listing locks. |
  | **Verified Review (`POST /orders/{id}/review`)** | `SELECT seller_id FROM orders WHERE id = :order_id` *(unlocked)* | `2. seller_profiles (FOR UPDATE)` → `3. orders (FOR UPDATE)` *(revalidate ownership, `COMPLETED`, `!complaint_open`, uniqueness)* | `2 → 3` | Strictly preserves `2 → 3` matching Account Deletion (`1 → 2`), preventing `orders ↔ seller_profiles` cycles while protecting `rating_count` / `rating_sum` counters. |
  | **Account Deletion (`POST /account/deletion-request`)** | None | `1. user_profiles (FOR UPDATE)` → `2. seller_profiles (FOR UPDATE, if exists)` | `1 → 2` | Strictly preserves `1 → 2` matching Checkout (`1 → 2 → 5`); blocks deletion if concurrent checkout commits a `PLACED` order first, or aborts concurrent checkout if deletion commits first. |
  | **Timer Execution (`Sec 11.1` `scheduled_jobs` Worker)** | `SELECT id, order_id, job_type FROM scheduled_jobs WHERE status='PENDING' AND next_retry_at <= NOW() ...` *(unlocked)* | `3. orders (FOR UPDATE)` → `4. scheduled_jobs (FOR UPDATE)` → `[5. seller_listings (ORDER BY id ASC FOR UPDATE) → 6. stock_movements (trigger)]` *(when timer restores stock)* | `3 → 4 → [5 → 6]` | Matches Seller Accept & Manual Cancel (`3 → 4 → 5 → 6`) and `04` v2.9 Sec 4.6 (`ADR-TIMER-LOCK-01`); eliminates `scheduled_jobs ↔ orders` AB-BA deadlocks. |

- **Transactional Outbox Guarantee:** Every order/dispute state transition inserts `order_status_history` + bilingual `notifications` + `notification_outbox` (`status = 'PENDING'`, `next_retry_at = NOW()`) inside the **exact same database transaction** before committing.

### 2.5 Idempotency Contract & Phone Privacy & Rate Limits
- **`Idempotency-Key` Header (`POST /orders`, Retry-Safe Transitions):**
  - `POST /orders` **requires** `Idempotency-Key: <string>` (UUID or <= 128 ASCII chars). Missing header returns `400 INVALID_IDEMPOTENCY_KEY`.
  - Under `READ COMMITTED`, FastAPI acquires `user_profiles FOR UPDATE` first, then checks `orders WHERE customer_id = :cid AND idempotency_key = :key` and executes the **full request parity comparison** in Section 7.1 Step 3 (without altering the schema): matching retries return `200 OK` (`X-Idempotency-Replay: true`) with zero duplicate rows/timers even if the saved `user_addresses` row was later edited or deleted; any mismatch in `seller_id`, `fulfilment_type`, `schedule_type`, slot timestamps, normalized `contact_phone`, `unavailable_pref`, `delivery_address_id`, or normalized `items[]` returns **`409 IDEMPOTENCY_CONFLICT`**. *(Concurrent bursts serialize on `user_profiles FOR UPDATE`, and Tx B sees Tx A's committed order cleanly under `READ COMMITTED`.)*
  - State-transition endpoints (`accept`, `cancel`, `handover`, `confirm-received`) are naturally idempotent under `orders ... FOR UPDATE`: if already transitioned to the exact target outcome by the same retry (e.g., `stock_restored_at IS NOT NULL` on repeated `cancel`), return current order state cleanly (`200 OK`) or `409 INVALID_STATE_TRANSITION` if another conflicting transition already moved the order.
- **Phone Privacy Masking (`PTS-05`, `04` Sec 4.9):**
  - Counterparty `contact_phone` (`customer_contact_phone` in Seller order responses; `seller_contact_phone` in Customer order responses) is **returned ONLY while**:
    `order_status NOT IN ('COMPLETED', 'REJECTED', 'EXPIRED_NO_RESPONSE', 'CANCELLED', 'FAILED_HANDOVER')` **OR** `complaint_open = TRUE` **OR** `(issue_window_ends_at IS NOT NULL AND NOW() < issue_window_ends_at)`.
  - Once `order_status` is closed (`COMPLETED` with `NOW() >= issue_window_ends_at` and `complaint_open = FALSE`, or `REJECTED`/`EXPIRED_NO_RESPONSE`/`CANCELLED`/`FAILED_HANDOVER`), serializers return `contact_phone: null`, `phone_masked: true`.
- **`slowapi` Sliding-Window Rate Limits (FYP Single-Instance):**
  - Guest discovery/search (`GET /discovery/*`, `POST /locations/snap`): `60 / minute` per IP.
  - Auth/account endpoints (`/auth/*`, `/account/*`): `20 / minute` per IP/user.
  - Order creation (`POST /orders`): `10 / minute` per authenticated `customer_id`.
  - Signed upload URL generation: `20 / minute` per authenticated `user_id`.

---

## 3. Auth, Profile, Addresses, Device Tokens & Account Deletion

| Method & Path | Tier | Auth / Role | Summary |
|---|---|---|---|
| `GET /api/v1/auth/me` | `FYP Mandatory` | Bearer JWT (Any verified Supabase user) | Hydrates/syncs `user_profiles` on first login (`customer` role assigned if profile new), returns roles & `seller_status` |
| `PATCH /api/v1/account/profile` | `FYP Mandatory` | Auth (`customer`\|`seller`) | Updates `full_name`, `contact_phone`, `preferred_language` (`en`\|`ur`) |
| `POST /api/v1/account/device-tokens` | `FYP Mandatory` | Auth (Any role) | Upserts FCM token in `user_device_tokens` (`is_active = TRUE`, `last_seen_at = NOW()`) |
| `DELETE /api/v1/account/device-tokens/{token_id}` | `FYP Mandatory` | Auth (Owner only) | Deactivates or removes caller's device FCM token on sign-out |
| `GET /api/v1/account/security-events` | `FYP Mandatory` | Auth (`customer`\|`seller`) | Paginated (`<= 30`) `user_security_events` list (`LOGIN_SUCCESS`, `PASSWORD_CHANGED`, etc.) |
| `POST /api/v1/account/security-events/password-changed` | `FYP Mandatory` | Auth (`customer`\|`seller`) | Records `PASSWORD_CHANGED` audit row in `user_security_events` post Supabase Auth update |
| `GET /api/v1/account/addresses` | `FYP Mandatory` | Auth (`customer`) | Lists caller's non-deleted saved delivery addresses |
| `POST /api/v1/account/addresses` | `FYP Mandatory` | Auth (`customer`) | Creates saved address; validates `(area_id, city_id)` against `faisalabad_areas` |
| `PATCH /api/v1/account/addresses/{address_id}` | `FYP Mandatory` | Auth (`customer` owner) | Updates address / sets `is_default = TRUE` (clears old default atomically) |
| `DELETE /api/v1/account/addresses/{address_id}` | `FYP Mandatory` | Auth (`customer` owner) | Soft-deletes address (`deleted_at = NOW()`, `is_default = FALSE`) |
| `POST /api/v1/account/deletion-request` | `FYP Mandatory` | Auth (`customer`\|`seller`) | Atomic blocking check + full customer/seller PII anonymization (`05` Sec 6) |

### 3.1 Key Auth & Deletion Contracts
- **`GET /api/v1/auth/me` (`200 OK`):**
  - *Transaction Boundary:* Single `READ COMMITTED` transaction. If `user_profiles` row does not yet exist for `jwt.sub` (first login after Supabase Auth signup + email confirmation), inserts `user_profiles` (`email = jwt.email`) and grants **only** `user_roles.role = 'customer'` (public endpoints can **never** grant `operational_admin` or `super_admin`), plus appends `LOGIN_SUCCESS` to `user_security_events` when `session_login = true` query param is sent.
  - *Response Schema:*
    ```json
    {
      "user_id": "uuid",
      "full_name": "Ali Hassan",
      "email": "ali@example.com",
      "contact_phone": "+923001234567",
      "preferred_language": "en",
      "roles": ["customer", "seller"],
      "seller_status": "VERIFIED_ACTIVE",
      "seller_id": "uuid",
      "is_restricted": false,
      "restriction_until": null,
      "is_banned": false
    }
    ```
    *(If no `seller_profiles` row exists, `seller_status` = `"NONE"`, `seller_id` = `null`.)*
- **`POST /api/v1/account/deletion-request` (`200 OK` | `409 DELETION_BLOCKED_ACTIVE_ORDERS_OR_DISPUTES`):**
  - *Transaction Boundary (`Tx 1` — `05` Sec 6):*
    1. Begin `READ COMMITTED` transaction.
    2. Lock `user_profiles WHERE id = :uid FOR UPDATE`; if `seller_profiles` exists, lock `seller_profiles WHERE user_id = :uid FOR UPDATE`.
    3. Check `orders` where `(customer_id = :uid OR seller_id = :seller_id)` for any row matching: `order_status NOT IN ('COMPLETED', 'REJECTED', 'EXPIRED_NO_RESPONSE', 'CANCELLED', 'FAILED_HANDOVER') OR complaint_open = TRUE OR payment_status IN ('DISCREPANCY_REPORTED', 'UNDER_ADMIN_INVESTIGATION')`.
    4. If any blocking row exists: roll back and return `409 Conflict` (`DELETION_BLOCKED_ACTIVE_ORDERS_OR_DISPUTES`, `details: { blocking_order_ids: [...], blocking_dispute_ids: [...] }`).
    5. Otherwise execute atomic PII anonymization across `user_roles` (`revoked_at = NOW()`), `user_device_tokens` (`is_active = FALSE`), `carts` (`DELETE`), `user_addresses`, **`user_profiles` (`anonymized_at = NOW()`, `deleted_at = COALESCE(deleted_at, NOW())`, PII/contact fields nulled)**, closed customer `orders` (`customer_contact_phone = NULL`, `delivery_address_snapshot = '{"anonymized": true}'`), and (if seller) `seller_profiles` (`verification_status = 'SUSPENDED'`, `deleted_at = NOW()`, `anonymized_at = NOW()`, PII/geo nulled), `seller_listings`, `seller_categories`, `seller_opening_hours`, `seller_service_areas`, `seller_verification_requests`, plus `user_security_events` (`ACCOUNT_ANONYMIZED`), and read any `seller_verification_documents.storage_path` list for `seller_id`. **Commit `Tx 1`.**
  - *Post-Commit External Cleanup & Recovery Policy (Zero Schema Changes, Zero Rollback):*
    - **Never Roll Back `Tx 1`:** Once PostgreSQL commits PII anonymization (`Tx 1`), external failures in Supabase Auth or Supabase Storage MUST NOT roll back or revert the DB anonymization, and the endpoint still returns `200 OK`. Because `user_profiles.anonymized_at IS NOT NULL` enforces `403 ACCOUNT_ANONYMIZED` on every protected endpoint (`Sec 2.3`), any unrevoked JWT has zero API access even while external cleanup is pending.
    - **Step A — Immediate Bounded In-Request Retries:** Post-commit, FastAPI runs idempotent cleanup with up to **3 bounded attempts** (`0.5s`, `1.5s`, `3.0s` backoff):
      1. Disable/delete `uid` in **Supabase Auth** (`auth.admin.delete_user(uid)` via `SUPABASE_SERVICE_ROLE_KEY`; treat `404 user_not_found` as idempotent success).
      2. Delete `seller_verification_documents.storage_path` objects from the private **`verification-docs`** bucket (`storage.from('verification-docs').remove(paths)`; treat already-absent objects as idempotent success).
    - **Step B — Failure Alerting & Response Status:** If any external call still fails after bounded retries, FastAPI emits a structured critical alert log (`event = "ANONYMIZATION_CLEANUP_FAILED"`, `user_id`, `seller_id`, failed target `AUTH_DISABLE | STORAGE_DELETE`, `storage_paths`, error detail) and returns `200 OK` with `cleanup_status: "PENDING_ASYNC_RETRY"` (instead of `"COMPLETED"`).
    - **Step C — Full Paginated Idempotent Background Reconciliation + Operational Runbook (No 30-Day Cutoff, Zero Schema Changes):** Both external cleanup targets already have permanent durable DB anchors (`user_profiles.id` where `anonymized_at IS NOT NULL`, and `seller_verification_documents.storage_path` joined via `seller_profiles.anonymized_at IS NOT NULL`) and both external APIs are naturally idempotent. To guarantee **zero silent loss of reconciliation for older failures** (beyond any fixed day window), the single worker process executes a rotating **keyset-paginated reconciliation pass** across **all** anonymized accounts (ordered deterministically by `(anonymized_at ASC, id ASC)`, batch size `50` per maintenance cycle, wrapping seamlessly back to the start once the end of the anonymized set is reached):
      ```sql
      SELECT up.id AS user_id, up.anonymized_at, sp.id AS seller_id
      FROM public.user_profiles up
      LEFT JOIN public.seller_profiles sp ON sp.user_id = up.id
      WHERE up.anonymized_at IS NOT NULL
        AND (up.anonymized_at, up.id) > (:cursor_anonymized_at, :cursor_user_id)
      ORDER BY up.anonymized_at ASC, up.id ASC
      LIMIT 50;
      ```
      - For each row in the batch (plus any `seller_verification_documents.storage_path` rows for `seller_id`), the worker idempotently verifies/completes Supabase Auth user deletion (`auth.admin.delete_user`, treating `404 user_not_found` as clean) and private `verification-docs` object removal (`storage.remove`, treating already-absent paths as clean).
      - **Process-Local Cursor, Crash-Safe Restart & Non-Blocking Advancement:**
        - The keyset cursor `(cursor_anonymized_at, cursor_user_id)` is **strictly process-local** (held exclusively in-memory inside the single logical worker process, never stored in PostgreSQL) and **unconditionally resets to its initial position `(-infinity, 00000000-0000-0000-0000-000000000000)` upon any worker restart or crash**.
        - **No Skipped Unprocessed Accounts After Crash:** The worker advances the process-local cursor **only after** the per-account cleanup loop for the current fetched batch finishes (never pre-advancing before processing). If a worker crashes mid-batch or restarts, resetting to the initial position guarantees zero unprocessed accounts are ever skipped; restarting from the beginning safely reprocesses previously cleaned accounts (and completes interrupted ones) because both external cleanups (`auth.admin.delete_user` treating `404 user_not_found` as clean; `storage.remove` treating already-absent paths as clean) are strictly idempotent.
        - **Non-Blocking Batch Advancement:** Even if an individual account's Auth or Storage cleanup raises an error during the batch, the worker MUST isolate the exception per account, attempt to emit an operational error log (`ANONYMIZATION_CLEANUP_FAILED`) inside a guarded `try/except` block, and **still advance `(cursor_anonymized_at, cursor_user_id)` to the last row fetched in that batch** (wrapping back to `(-infinity, zero-uuid)` when a pass returns fewer than `50` rows) **even if logging itself fails**. Neither a persistent external failure nor a logging error may ever stall cursor advancement or obstruct subsequent accounts; failed accounts are automatically revisited when the scan wraps around or on restart.
      - For immediate operator intervention during prolonged external outages, admins/engineers can also run the same idempotent CLI directly from `ANONYMIZATION_CLEANUP_FAILED` alerts (`python -m app.ops.reconcile_anonymization --user-id <uuid>` or `--all`).
  - *Response (`200 OK`):* `{ "status": "ANONYMIZED", "anonymized_at": "2026-12-04T10:00:00Z", "cleanup_status": "COMPLETED" }`. *(Or `"cleanup_status": "PENDING_ASYNC_RETRY"` if post-commit external Auth/Storage retries remain queued for async reconciliation.)*

---

## 4. Geography, Public Guest Discovery, Ranking & Price Comparison

| Method & Path | Tier | Auth / Role | Summary |
|---|---|---|---|
| `GET /api/v1/cities` | `FYP Mandatory` | Public (Guest allowed) | Lists `cities WHERE is_active = TRUE` (`faisalabad`) |
| `GET /api/v1/cities/{city_id}/areas` | `FYP Mandatory` | Public (Guest allowed) | Lists active `faisalabad_areas` (`id`, `name_en`, `name_ur`, `centroid_lat`, `centroid_lng`) |
| `POST /api/v1/locations/snap` | `FYP Mandatory` | Public (Guest allowed, `60/m`) | Haversine distance from `(lat, lng)` to active area centroids; snaps if `<= platform_settings.gps_snap_threshold_km` (`3.0 km`) |
| `GET /api/v1/discovery/shops` | `FYP Mandatory` | Public (Guest allowed, `60/m`) | 2-tier shop discovery (`Open Now` first, `Closed/Vacation` grayed at bottom); Delivery area/radius filter or Pickup `10 km` / `city_wide` filter |
| `GET /api/v1/discovery/shops/{seller_id}` | `FYP Mandatory` | Public (Guest allowed) | Verified active shop details, opening hours, service areas, delivery fee, `min_order_amount_pkr`, seller categories, live open badge |
| `GET /api/v1/discovery/shops/{seller_id}/listings` | `FYP Mandatory` | Public (Guest allowed) | Paginated (`<= 30`) storefront listings (`deleted_at IS NULL AND moderation_status = 'ACTIVE'`) with computed `effective_is_available` |
| `GET /api/v1/discovery/search` | `FYP Mandatory` | Public (Guest allowed, `60/m`) | Bilingual `pg_trgm` / `ILIKE` search across English, Urdu, and `roman_urdu_aliases` for shops & listings in coverage |
| `GET /api/v1/discovery/global-products/{global_product_id}/compare` | `FYP Mandatory` | Public (Guest allowed) | Cross-seller price comparison sorted by `normalized_unit_price_pkr ASC, distance_km ASC` for standard-unit active listings |
| `GET /api/v1/discovery/shops/{seller_id}/reviews` | `FYP Mandatory` | Public (Guest allowed) | Paginated (`<= 30`) `PUBLISHED` verified reviews + rating summary |
| `GET /api/v1/sellers/{seller_id}/voice-catalogue` | `Phase 2 Seam` | Bearer JWT (Authenticated read-only) | Read-only seller catalogue export for future Urdu Voice Assistant (`04` Sec 4.9); strictly zero write/order capability |

### 4.1 Discovery & Ranking Rules (`04` Sec 4.8 & Sec 5)
- **`GET /api/v1/discovery/shops` Query Params:**
  - `city_id: UUID` *(required)*
  - `fulfilment_type: 'DELIVERY' | 'PICKUP'` *(required)*
  - `area_id: UUID | null` *(required when `fulfilment_type = 'DELIVERY'`)*
  - `lat: float`, `lng: float` *(required for distance calculation & Pickup radius filtering)*
  - `city_wide: bool = false` *(applies only when `fulfilment_type = 'PICKUP'`; overrides `pickup_default_radius_km` `10 km` up to `pickup_city_cap_km` `25 km` or full active city)*
  - `category_id: UUID | null` *(optional `marketplace_categories.id` filter)*
  - `limit: int = 20` *(max `20`)*, `offset: int = 0`
- **Visibility & Open Status:**
  - Strictly filters `seller_profiles.verification_status = 'VERIFIED_ACTIVE' AND seller_profiles.deleted_at IS NULL` (`PENDING_VERIFICATION` / `ON_HOLD` / `SUSPENDED` / `REJECTED` never appear).
  - `is_currently_open` evaluates to `TRUE` iff: `is_manually_open = TRUE` AND `(temp_closed_until IS NULL OR temp_closed_until <= NOW())` AND NOT (`vacation_start_date IS NOT NULL AND current_date_karachi BETWEEN vacation_start_date AND vacation_end_date`) AND current `Asia/Karachi` time falls within a `seller_opening_hours` window for today's `day_of_week`.
  - **Ranking Mode:**
    - `[FYP Mandatory]`: Tier 1 (`is_currently_open = TRUE`) sorted by `distance_km ASC, seller_id ASC`, then Tier 2 (`is_currently_open = FALSE`, grayed out + `closed_reason_badge`) sorted by `distance_km ASC, seller_id ASC`.
    - `[FYP Stretch]`: Tier 1 sorted by `RankScore DESC` (`w_d * DistanceScore + w_r * RatingScore + w_rel * ReliabilityScore` using `platform_settings` weights & rolling 30d `orders`), Tier 2 grayed out below.
- **`GET /api/v1/discovery/global-products/{global_product_id}/compare`:**
  - Includes **only** listings where `global_product_id = :id`, `normalized_base_unit IS NOT NULL` (excludes `custom` units), `deleted_at IS NULL`, `moderation_status = 'ACTIVE'`, `seller_is_available = TRUE`, `(stock_mode = 'TOGGLE' OR stock_qty > 0)`, and seller `verification_status = 'VERIFIED_ACTIVE'` covering caller's `area_id`/pickup radius.

---

## 5. Seller Onboarding, Verification, Profile & Catalogue

All `/api/v1/seller/*` endpoints require a valid JWT whose DB `user_profiles` is neither anonymized (`403 ACCOUNT_ANONYMIZED`) nor banned/restricted (`403 ACCOUNT_BANNED` / `403 ACCOUNT_RESTRICTED`). Unless noted (onboarding/draft setup), seller mutations require an active `seller` role in `user_roles` and ownership `seller_profiles.user_id == current_user.id`.

| Method & Path | Tier | Auth / Role | Summary |
|---|---|---|---|
| `POST /api/v1/seller/onboarding/upload-url` | `FYP Mandatory` | Auth (Any non-banned user) | Validates MIME (`image/jpeg`, `image/png`, `image/webp`) & size (`<= 2 MB`), returns 5-min signed upload URL in private `verification-docs` bucket |
| `POST /api/v1/seller/onboarding` | `FYP Mandatory` | Auth (Any non-banned user) | Creates `seller_profiles` (`PENDING_VERIFICATION`), grants `seller` role in `user_roles`, creates `BASIC` `seller_verification_requests` + `seller_verification_documents`, logs `SELLER_MODE_ACTIVATED` |
| `POST /api/v1/seller/verification/additional` | `FYP Mandatory` | Auth (`seller`, `ADDITIONAL_VERIFICATION_REQUIRED`) | Submits `ADDITIONAL` verification documents (`uq_seller_verif_pending`) & moves `seller_profiles.verification_status` back to `PENDING_VERIFICATION` |
| `GET /api/v1/seller/profile` | `FYP Mandatory` | Auth (`seller`) | Returns seller profile, verification status/feedback, availability controls, opening hours, and service areas |
| `PATCH /api/v1/seller/profile` | `FYP Mandatory` | Auth (`seller`, non-`SUSPENDED`) | Updates shop names, contact phone, pickup/delivery toggles, `default_delivery_fee_pkr`, `max_delivery_radius_km`, nullable `min_order_amount_pkr` |
| `PATCH /api/v1/seller/availability` | `FYP Mandatory` | Auth (`seller`, non-`SUSPENDED`) | Updates 4 availability controls: `is_manually_open`, `temp_closed_until`/`temp_close_reason`, `vacation_start_date`/`vacation_end_date` |
| `PUT /api/v1/seller/opening-hours` | `FYP Mandatory` | Auth (`seller`, non-`SUSPENDED`) | Replaces weekly `seller_opening_hours` (`close_time > open_time`, non-overlapping slots per `day_of_week` `0..6`) atomically |
| `PUT /api/v1/seller/service-areas` | `FYP Mandatory` | Auth (`seller`, non-`SUSPENDED`) | Replaces `seller_service_areas` (verifies every `area_id` belongs to `seller.city_id` and `delivery_fee_override_pkr >= 0`) |
| `GET /api/v1/seller/global-products` | `FYP Mandatory` | Auth (`seller`) | Lists active `global_products` for 1-tap import into shop listings |
| `GET /api/v1/seller/categories` | `FYP Mandatory` | Auth (`seller`) | Lists seller's non-deleted `seller_categories` |
| `POST /api/v1/seller/categories` | `FYP Mandatory` | Auth (`seller`) | Creates shop category (`uq_seller_categories_name`) |
| `PATCH /api/v1/seller/categories/{category_id}` | `FYP Mandatory` | Auth (`seller` owner) | Updates category names/order/`is_active` |
| `DELETE /api/v1/seller/categories/{category_id}` | `FYP Mandatory` | Auth (`seller` owner) | Soft-deletes category (`deleted_at = NOW()`, `is_active = FALSE`); blocks if active non-deleted listings reference it |
| `GET /api/v1/seller/listings` | `FYP Mandatory` | Auth (`seller`) | Paginated (`<= 30`) seller catalogue including `stock_mode`, `stock_qty`, `seller_is_available`, `effective_is_available`, and `has_newer_global_version` badge |
| `POST /api/v1/seller/listings` | `FYP Mandatory` | Auth (`seller`, non-`SUSPENDED`) | Publishes listing (or draft if `PENDING_VERIFICATION`); validates `seller_category_id` belongs to `seller_id`, `price_pkr > 0`, unit, stock rule; returns non-blocking `warnings[]` on duplicate titles |
| `PATCH /api/v1/seller/listings/{listing_id}` | `FYP Mandatory` | Auth (`seller` owner, non-`SUSPENDED`) | Updates title, price, unit, category, `seller_is_available`, `stock_qty`, or **`stock_mode`** (enforces **unresolved reservation lock**!) |
| `DELETE /api/v1/seller/listings/{listing_id}` | `FYP Mandatory` | Auth (`seller` owner) | Soft-delete (`deleted_at = NOW()`, `seller_is_available = FALSE`); **never hard-deletes** so `order_item_snapshots` and `stock_movements` stay intact |
| `POST /api/v1/seller/listings/{listing_id}/acknowledge-global-version` | `FYP Mandatory` | Auth (`seller` owner) | Updates `acknowledged_global_version = global_products.current_version` (and optionally applies `title_*` / `default_unit_type` only if explicitly requested by seller) |
| `POST /api/v1/seller/global-product-suggestions` | `FYP Mandatory` | Auth (`seller`) | Suggests custom item to Global Library; verifies `source_listing_id` belongs to `seller_id` |

### 5.1 Critical Inventory Lock Contract: `PATCH /api/v1/seller/listings/{listing_id}` (`04` Sec 4.3)
- **Seller-Facing Availability & Stock Rules:**
  - Updating `seller_is_available` or incrementing/setting `stock_qty` on a `NUMERICAL` listing never alters existing reservations.
  - **Changing `stock_mode` (`NUMERICAL` ↔ `TOGGLE`) Transaction Boundary:**
    1. Begin `READ COMMITTED` transaction.
    2. Acquire row lock: `SELECT * FROM seller_listings WHERE id = :listing_id AND seller_id = :seller_id AND deleted_at IS NULL FOR UPDATE`.
    3. If `new_stock_mode != existing.stock_mode`:
       Run unresolved reservation check:
       ```sql
       SELECT 1
       FROM public.stock_movements sm
       JOIN public.orders o ON o.id = sm.order_id
       WHERE sm.listing_id = :listing_id
         AND sm.movement_type IN ('RESERVE', 'RESERVE_ADJUST')
         AND o.stock_reserved_at IS NOT NULL
         AND o.stock_restored_at IS NULL
         AND o.order_status NOT IN ('DELIVERED_PENDING_CONFIRM', 'COMPLETED')
         AND NOT EXISTS (
             SELECT 1 FROM public.stock_movements r
             WHERE r.reversed_movement_id = sm.id
         )
       LIMIT 1;
       ```
       If a row exists → roll back and return **`409 Conflict`** (`UNRESOLVED_RESERVATIONS_EXIST`), explaining the seller can pause `seller_is_available = false` while open orders finish.
    4. If zero unresolved reservations exist: enforce `TOGGLE => stock_qty = NULL` or `NUMERICAL => stock_qty >= 0` (`chk` invariant) and commit.

---

## 6. Customer Cart & Checkout Slots

| Method & Path | Tier | Auth / Role | Summary |
|---|---|---|---|
| `GET /api/v1/cart` | `FYP Mandatory` | Auth (`customer`) | Returns caller's single-seller cart, computed line totals, live availability flags, and delivery eligibility for `?address_id=` |
| `PUT /api/v1/cart/items` | `FYP Mandatory` | Auth (`customer`) | Adds/updates item quantity (`> 0`); checks 1-seller cart rule (`confirm_seller_switch`) and `effective_is_available = TRUE` |
| `DELETE /api/v1/cart/items/{listing_id}` | `FYP Mandatory` | Auth (`customer`) | Removes item; deletes empty `carts` header if last item removed |
| `DELETE /api/v1/cart` | `FYP Mandatory` | Auth (`customer`) | Clears active cart |
| `POST /api/v1/cart/merge` | `FYP Mandatory` | Auth (`customer`) | Merges guest local cart array into authenticated DB cart at checkout (`AC-1.1`) |
| `GET /api/v1/sellers/{seller_id}/delivery-slots` | `FYP Stretch` | Public / Auth | Computes available `Today` & `Tomorrow` 1-hour slots in `Asia/Karachi` enforcing the **60-min cutoff** |

### 6.1 Cart Conflict & Slot Rules
- **`PUT /api/v1/cart/items` Body:** `{ "listing_id": "uuid", "quantity": "2.000", "confirm_seller_switch": false }`
  - If `carts` exists for `customer_id` with `carts.seller_id <> listing.seller_id`:
    - If `confirm_seller_switch == false`: return `409 Conflict` (`CART_SELLER_CONFLICT`, `details: { current_seller_id, current_shop_name_en, incoming_seller_id }`).
    - If `confirm_seller_switch == true`: inside one transaction, delete old `carts` (cascading `cart_items`), insert new `carts`, insert `cart_items`.
  - Out-of-stock / deleted / moderated / non-`VERIFIED_ACTIVE` listings return `409 ITEM_UNAVAILABLE`.
- **`GET /api/v1/sellers/{seller_id}/delivery-slots` (`[FYP Stretch]`):**
  - Evaluates `seller_opening_hours` for `today_karachi` and `tomorrow_karachi` (skipping dates inside `[vacation_start_date, vacation_end_date]`).
  - Splits open intervals into 1-hour `[slot_start, slot_end]` windows; includes a slot iff `slot_start_utc >= NOW() + INTERVAL '60 minutes'` (`AC-5.1`).

---

## 7. Order Placement & Customer/Seller Order Views

| Method & Path | Tier | Auth / Role | Summary |
|---|---|---|---|
| `POST /api/v1/orders` | `FYP Mandatory` | Auth (`customer`, `10/m`, **`Idempotency-Key` required**) | Lock-first atomic COD order placement (`PLACED`), snapshot freeze, `OP01_SELLER_RESPONSE` timer + outbox |
| `GET /api/v1/orders` | `FYP Mandatory` | Auth (`customer`) | Paginated (`<= 30`) customer orders (`?status_group=active|history`) |
| `GET /api/v1/orders/{order_id}` | `FYP Mandatory` | Auth (`customer` owner) | Order detail with 3 status dimensions, snapshots, history timeline, active proposals, phone privacy gate |
| `GET /api/v1/seller/orders` | `FYP Mandatory` | Auth (`seller`) | Paginated (`<= 30`) seller orders (`?tab=new|preparing|dispatch_ready|completed|cancelled`) |
| `GET /api/v1/seller/orders/{order_id}` | `FYP Mandatory` | Auth (`seller` owner) | Seller order detail with 3 status dimensions, snapshots, stock movement summary, phone privacy gate |

### 7.1 `POST /api/v1/orders` Exact Request, Validation & Transaction Contract (`04` Sec 4.4)
- **Headers:** `Authorization: Bearer <jwt>`, **`Idempotency-Key: <string>`** *(required)*.
- **Request Body:**
  ```json
  {
    "seller_id": "uuid",
    "fulfilment_type": "DELIVERY",
    "schedule_type": "IMMEDIATE",
    "scheduled_slot_start": null,
    "scheduled_slot_end": null,
    "delivery_address_id": "uuid",
    "contact_phone": "+923001234567",
    "unavailable_pref": "ASK_ME_FIRST",
    "items": [
      { "listing_id": "uuid", "quantity": "2.000" }
    ]
  }
  ```
  *(Duplicate `listing_id` entries in `items[]` are aggregated cleanly by `listing_id` before snapshot insertion so `order_item_snapshots` satisfies `UNIQUE (order_id, listing_id)`.)*
- **Exact `READ COMMITTED` Transaction Steps:**
  1. Open transaction with explicit **`READ COMMITTED`** isolation.
  2. **Lock customer profile FIRST:** `SELECT id, is_banned, is_restricted, restriction_until, anonymized_at FROM public.user_profiles WHERE id = :customer_id FOR UPDATE`.
     - Reject **`403 ACCOUNT_ANONYMIZED`** if `anonymized_at IS NOT NULL`.
     - Reject **`403 ACCOUNT_BANNED`** if `is_banned = TRUE`.
     - Reject **`403 ACCOUNT_RESTRICTED`** if `is_restricted = TRUE AND (restriction_until IS NULL OR restriction_until > NOW())`.
  3. **Complete Idempotency Lookup & Request Parity Check AFTER acquiring `user_profiles` lock (Zero Schema Changes):**
     `SELECT * FROM public.orders WHERE customer_id = :customer_id AND idempotency_key = :idempotency_key`.
     - If found, load `order_item_snapshots` (`WHERE order_id = existing.id AND added_via_proposal_id IS NULL`). **Do NOT query `user_addresses` or compare current mutable address contents during replay.**
     - Verify **every** request parameter matches the original order identically:
       - `req.seller_id == existing.seller_id`
       - `req.fulfilment_type == existing.fulfilment_type`
       - `req.schedule_type == existing.schedule_type`
       - `req.scheduled_slot_start == existing.scheduled_slot_start` AND `req.scheduled_slot_end == existing.scheduled_slot_end`
       - `normalize_phone(req.contact_phone) == existing.customer_contact_phone`
       - `req.unavailable_pref == existing.unavailable_pref`
       - Fulfilment address ID parity:
         - If `PICKUP`: `req.delivery_address_id IS NULL` AND `existing.delivery_area_id IS NULL` AND `existing.delivery_address_snapshot IS NULL`.
         - If `DELIVERY`: `req.delivery_address_id IS NOT NULL` AND `str(req.delivery_address_id) == existing.delivery_address_snapshot['address_id']` *(compares strictly against the frozen `address_id` recorded at placement, without reading current mutable `user_addresses` fields — so an identical retry still replays the original order even if the saved address was subsequently edited or soft-deleted, while a different `delivery_address_id`, even within the same `delivery_area_id`, fails parity)*.
       - Normalized `items[]` (aggregated by `listing_id` summing quantities, sorted by `listing_id ASC`) equals `[(s.listing_id, s.original_quantity) ...]` *(strictly comparing against immutable `original_quantity` so later post-placement item adjustments never cause false conflicts on network retries)*.
     - If ALL checks match → return `200 OK` with the existing serialized order + `X-Idempotency-Replay: true` (creating zero new rows/timers).
     - If ANY check differs → roll back and return **`409 Conflict` (`IDEMPOTENCY_CONFLICT`)**. *(Retains `UNIQUE (customer_id, idempotency_key)` on `orders` as final invariant.)*
  4. **Max-3 `PLACED` orders check:**
     `SELECT COUNT(*) FROM public.orders WHERE customer_id = :customer_id AND order_status = 'PLACED'`.
     - If `count >= 3`: roll back and return `409 Conflict` (`MAX_OPEN_ORDERS_REACHED`).
  5. **Lock `seller_profiles` (`FOR SHARE`) & `seller_listings` (`ORDER BY id ASC FOR SHARE`), Validate Seller, Coverage, Scheduling, Stock Pre-Check & Minimum Order:**
     - **Acquire shared seller row lock BEFORE reading verification/deletion state or locking listings** (preserving canonical lock order `user_profiles -> seller_profiles -> seller_listings`):
       ```sql
       SELECT id, user_id, verification_status, deleted_at, city_id,
              is_manually_open, temp_closed_until, vacation_start_date, vacation_end_date,
              pickup_enabled, delivery_enabled, max_delivery_radius_km,
              default_delivery_fee_pkr, min_order_amount_pkr
       FROM public.seller_profiles
       WHERE id = :seller_id
       FOR SHARE;
       ```
       - Verify `FOUND` and `deleted_at IS NULL` (else `404 RESOURCE_NOT_FOUND`), and `verification_status = 'VERIFIED_ACTIVE'` (else `403 SELLER_NOT_VERIFIED_ACTIVE`) **while holding `FOR SHARE`**.
       - *Concurrency Serialization (`Sec 3.1`):* Concurrent checkouts share `FOR SHARE` without blocking one another, while `POST /account/deletion-request` acquires `FOR UPDATE` on `seller_profiles`. Under `READ COMMITTED`, if deletion commits first, order placement waits on `FOR SHARE` and observes `SUSPENDED` / `deleted_at IS NOT NULL` and aborts cleanly; if order placement holds `FOR SHARE` first, seller deletion waits on `FOR UPDATE` and then observes the newly committed `PLACED` order and blocks with `409 DELETION_BLOCKED_ACTIVE_ORDERS_OR_DISPUTES`.
     - If `fulfilment_type = 'DELIVERY'`: verify `delivery_enabled = TRUE`, `delivery_address_id` belongs to `customer_id` (`deleted_at IS NULL`), `area_id` is in `seller_service_areas` for `seller_id`, and Haversine `distance_km <= max_delivery_radius_km` (if configured) → otherwise `422 OUTSIDE_DELIVERY_AREA`. Compute `delivery_fee_pkr` (`COALESCE(area.delivery_fee_override_pkr, seller.default_delivery_fee_pkr)`).
     - If `fulfilment_type = 'PICKUP'`: verify `pickup_enabled = TRUE`, `delivery_fee_pkr = 0.00`, `delivery_address_id = NULL`.
     - If `schedule_type = 'IMMEDIATE'`: verify shop `is_currently_open = TRUE` (`Asia/Karachi`) and `scheduled_slot_start IS NULL AND scheduled_slot_end IS NULL`.
     - If `schedule_type = 'SCHEDULED'` (`[FYP Stretch]`): verify 1-hour slot is within `Today` or `Tomorrow` shop hours and `scheduled_slot_start >= NOW() + INTERVAL '60 minutes'` (`422 SLOT_CUTOFF_PASSED`).
     - **Acquire shared row locks on all requested `seller_listings` in deterministic `listing_id ASC` order BEFORE validating listing metadata or creating order snapshots:**
       ```sql
       SELECT id, seller_id, global_product_id, title_en, title_ur,
              price_pkr, unit_type, normalized_base_unit,
              stock_mode, stock_qty, seller_is_available,
              moderation_status, deleted_at
       FROM public.seller_listings
       WHERE id = ANY(:requested_listing_ids)
         AND seller_id = :seller_id
       ORDER BY id ASC
       FOR SHARE;
       ```
       - Verify all `requested_listing_ids` are returned (`404 RESOURCE_NOT_FOUND` if missing or owned by a different seller), `deleted_at IS NULL`, `moderation_status = 'ACTIVE'`, `seller_is_available = TRUE`, and (if `stock_mode = 'NUMERICAL'`) `stock_qty >= agg_qty` (`409 INSUFFICIENT_STOCK` / `ITEM_UNAVAILABLE` on shortfall).
       - *Snapshot Consistency & Deferred Reservation (`04` Sec 4.3–4.4):* Holding `FOR SHARE` in deterministic `id ASC` order prevents concurrent `PATCH /seller/listings/{id}` mutations (`FOR UPDATE`) from altering prices, units, availability, or deletion state between validation and `order_item_snapshots` insertion in Step 6, while permitting concurrent checkouts to run in parallel without write-lock contention. **Checkout performs pre-validation only — it NEVER decrements `stock_qty` and NEVER inserts `stock_movements`.** Actual atomic stock reservation (`ORDER BY id ASC FOR UPDATE` + `stock_qty` decrement + `RESERVE` ledger insertion) occurs strictly upon Seller Acceptance (`POST /api/v1/seller/orders/{order_id}/accept`).
     - Compute `items_subtotal_pkr = SUM(ROUND(price_pkr * agg_qty, 2))` from the `FOR SHARE`-locked listing rows. If `seller.min_order_amount_pkr IS NOT NULL AND items_subtotal_pkr < seller.min_order_amount_pkr`: reject `422 BELOW_MINIMUM_ORDER_AMOUNT`.
     - Read `platform_settings` (`platform_fee_pkr = default_platform_fee_pkr` [`0.00`], `commission_rate_bps = default_commission_rate_bps` [`0`], `commission_amount_pkr = 0.00`, `total_cod_due_pkr = items_subtotal_pkr + delivery_fee_pkr + platform_fee_pkr`).
  6. **Atomic Inserts & Timer Creation:**
     - Insert `orders` (`PLACED`, `COD_PENDING`, `NOT_STARTED`, `customer_contact_phone`, and frozen `delivery_address_snapshot` storing `{"address_id", "area_id", "label", "street_address", "landmark", "lat", "lng"}` for `DELIVERY` or `NULL` for `PICKUP`).
     - Insert `order_item_snapshots` (`original_*` = `active_*`, `line_status = 'ACTIVE'`).
     - Insert `order_status_history` (`NULL -> PLACED`, `customer`).
     - Compute `OP-01` target deadline (`NOW() + 15m` if currently open; else `next_shop_open_at_utc + 15m` for after-hours scheduled orders) and insert `scheduled_jobs` (`OP01_SELLER_RESPONSE`, `status = 'PENDING'`, `run_at = deadline`, `next_retry_at = deadline`).
     - Insert seller + customer `notifications` & `notification_outbox` (`order:{id}:ORDER_PLACED:1:user:{uid}:{role}`).
     - Delete active `carts` for `customer_id`. Commit and return **`201 Created`**.

---

## 8. Order Lifecycle, Fulfilment, Stock Movements & Cancellation APIs

Every endpoint in this section executes inside **`READ COMMITTED`**, acquires **`SELECT ... FROM public.orders WHERE id = :order_id FOR UPDATE`** first, verifies ownership (`customer` vs `seller`), validates current `order_status` / `payment_status` / `delivery_status`, cancels any superseded `PENDING` `scheduled_jobs`, writes `order_status_history` + `notifications` + `notification_outbox`, and returns the updated Order DTO.

### 8.1 Seller Acceptance, Rejection & Fulfilment Progression
| Method & Path | Tier | Role | Origin → Target States & Atomic Behavior |
|---|---|---|---|
| `POST /api/v1/seller/orders/{order_id}/accept` | `FYP Mandatory` | `seller` owner | **`PLACED` → `ACCEPTED`**. Body: `{ "eta_minutes": 45 }` *(required for `IMMEDIATE` + `DELIVERY`: quick preset `30\|45\|60` or integer `5..240`; sets `promised_eta_at = NOW() + eta_minutes`)*. Cancels `OP01_SELLER_RESPONSE`. Locks `seller_listings WHERE id = ANY(:listing_ids) AND seller_id = :sid AND deleted_at IS NULL ORDER BY id ASC FOR UPDATE`; verifies `seller_is_available = TRUE` and `stock_qty >= active_quantity` for every `NUMERICAL` line (`409 INSUFFICIENT_STOCK` / `ITEM_UNAVAILABLE` on shortfall); decrements `stock_qty` (never touching `seller_is_available`), sets `orders.stock_reserved_at = NOW()`, and inserts **`RESERVE`** rows (`quantity_delta = -active_quantity`, `operation_id = NULL`, `reversed_movement_id = NULL`) into `stock_movements`. For `DELIVERY`, schedules **`OP07_MISSED_SLOT_CHECK`** (`run_at = COALESCE(promised_eta_at, scheduled_slot_end) + 15m`). |
| `POST /api/v1/seller/orders/{order_id}/reject` | `FYP Mandatory` | `seller` owner | **`PLACED` → `REJECTED`** (`COD_PENDING -> NOT_APPLICABLE_CANCELLED`, `NOT_STARTED -> NOT_FULFILLED_CANCELLED`). Body: `{ "reason": "string (required)" }`. Cancels `OP01_SELLER_RESPONSE`. Zero stock movement needed (`stock_reserved_at IS NULL`). |
| `POST /api/v1/seller/orders/{order_id}/start-preparing` | `FYP Mandatory` | `seller` owner | **`ACCEPTED` → `PREPARING`** (`preparing_started_at = NOW()`). Blocked (`409 BLOCKED_BY_ACTIVE_SUB_WORKFLOW`) if in `MODIFICATION_REQUESTED`, `PREP_CANCEL_REQUESTED`, or `ADMIN_ESCALATED`. |
| `POST /api/v1/seller/orders/{order_id}/ready-for-pickup` | `FYP Mandatory` | `seller` owner | **`PREPARING` → `READY_FOR_PICKUP`** (`PICKUP` only; `delivery_status: NOT_STARTED -> AWAITING_PICKUP`, `ready_for_pickup_at = NOW()`). Blocked during escalation/modification. |
| `POST /api/v1/seller/orders/{order_id}/dispatch` | `FYP Mandatory` | `seller` owner | **`PREPARING` → `OUT_FOR_DELIVERY`** (`DELIVERY` only; `delivery_status -> DISPATCHED_BY_SELLER`, `dispatched_at = NOW()`). Optional `{ "revised_eta_minutes": 20 }` if `delivery_status = 'MISSED_SLOT_REVISED_ETA'`, updating `revised_eta_at` and ensuring `OP07_MISSED_SLOT_CHECK` matches `COALESCE(revised_eta_at, promised_eta_at, scheduled_slot_end) + 15m` while `missed_slot_flag_count < 2`. |
| `POST /api/v1/seller/orders/{order_id}/revised-eta` | `FYP Stretch` | `seller` owner | Allowed when `delivery_status = 'MISSED_SLOT_REVISED_ETA'` (in `ACCEPTED`/`PREPARING`/`OUT_FOR_DELIVERY`) and `missed_slot_flag_count < 2` (`409 MISSED_SLOT_MAX_FLAGS_REACHED` if `>= 2`). Body: `{ "revised_eta_minutes": 25 }`. Updates `revised_eta_at`, restores `delivery_status = 'DISPATCHED_BY_SELLER'` if `OUT_FOR_DELIVERY`, and schedules next `OP07_MISSED_SLOT_CHECK` (`revised_eta_at + 15m`). |
| `POST /api/v1/seller/orders/{order_id}/handover` | `FYP Mandatory` | `seller` owner | Allowed from `READY_FOR_PICKUP`, `OUT_FOR_DELIVERY`, or `DISPATCH_INTERCEPT_REQUESTED` (`02` Diagram 3; idempotent `200 OK` if already `DELIVERED_PENDING_CONFIRM` with identical handover outcome). **Deterministic COD Payload:** `{ "cash_received": bool, "collected_cash_pkr": "450.00", "discrepancy_note": string | null }` (`collected_cash_pkr` required `>= 0.00`, 2dp).<br/>• **`cash_received` meaning:** `true` = exact full `orders.total_cod_due_pkr` collected; `false` = non-exact cash collected (zero, partial, or excess).<br/>• **Validation & Rejection (`422 VALIDATION_ERROR`):** Reject if `cash_received = true` and (`collected_cash_pkr != total_cod_due_pkr` OR `discrepancy_note` is non-empty); reject if `cash_received = false` and (`collected_cash_pkr == total_cod_due_pkr` OR `discrepancy_note` is missing/blank).<br/>• **State & Payment Outcome (Zero New Payment States):** Always sets `order_status = 'DELIVERED_PENDING_CONFIRM'`, `delivery_status = 'HANDED_OVER'`, `handed_over_at = NOW()`, `issue_window_ends_at = NOW() + 2h`, `orders.collected_cash_pkr = collected_cash_pkr`, cancels `OP04_DISPATCH_INTERCEPT` / `OP07_MISSED_SLOT_CHECK`, and schedules **`OP06_HANDOVER_AUTOCOMPLETE`** (`+2h`). When `cash_received = true` (`collected_cash_pkr == total_cod_due_pkr`) → `payment_status = 'COD_COLLECTED'`. When `cash_received = false` (covering **zero** `0.00`, **partial** `0 < x < total_cod_due_pkr`, **and excess** `x > total_cod_due_pkr`) → `payment_status = 'DISCREPANCY_REPORTED'` and inserts `cod_discrepancies` (`expected_cash_pkr = total_cod_due_pkr`, `claimed_cash_pkr = collected_cash_pkr`, `description = discrepancy_note`, `reported_by_role = 'seller'`, `status = 'DISCREPANCY_REPORTED'`) for Admin resolution into existing `RESOLVED_ADJUSTED` / `RESOLVED_CONFIRMED`. |
| `POST /api/v1/seller/orders/{order_id}/failed-handover` | `FYP Mandatory` | `seller` owner | Allowed from `OUT_FOR_DELIVERY`/`DISPATCH_INTERCEPT_REQUESTED` (`DELIVERY`) or `READY_FOR_PICKUP` (`PICKUP`: **`CUS_PICKUP_NO_SHOW` requires `NOW() >= ready_for_pickup_at + 2h` OR current `Asia/Karachi` time past shop close**, else `409 PICKUP_NOSHOW_WINDOW_NOT_MET`). Body: `{ "reason": "CUS_UNREACHABLE|CUS_REFUSED_COD|CUS_PICKUP_NO_SHOW|SEL_FAILED", "note": "string", "evidence_image_path": "optional (dispute-evidence private bucket)", "restore_stock": true }`. Sets `FAILED_HANDOVER`, `NOT_APPLICABLE_CANCELLED`, `FAILED_ATTEMPT`, `failed_handover_admin_status = 'PENDING_REVIEW'`. Restores stock strictly 1-to-1 **only if `restore_stock = true`** (manual seller choice per `02` Sec 6 Key Rules); detail views expose `failed_handover_image_path` via 5-min signed URLs to order parties & Admins. |

### 8.2 Unavailable Items (`OP-05`) & Pre-Prep Modifications (`D-20`)
| Method & Path | Tier | Role | Origin → Target States & Stock Ledger Behavior |
|---|---|---|---|
| `POST /api/v1/seller/orders/{order_id}/unavailable-items` | `FYP Mandatory` | `seller` owner | Allowed ONLY in `PLACED`, `ACCEPTED`, `PREPARING` (blocked if already in `MODIFICATION_REQUESTED`, `PREP_CANCEL_REQUESTED`, `ADMIN_ESCALATED`, `DISPATCH_INTERCEPT_REQUESTED`, `OUT_FOR_DELIVERY`). Body: `{ "unavailable_items": [{ "listing_id": "uuid", "action": "REMOVE|SUBSTITUTE|SET_QTY", "target_listing_id": "uuid|null", "new_quantity": "0.000" }], "accept_remaining_if_placed": true, "eta_minutes": 45 }`. Branches strictly on `orders.unavailable_pref`:<br/>• **`ASK_ME_FIRST`:** Inserts `order_change_proposals` (`UNAVAILABLE_ASK_FIRST`, `origin_state = order.order_status`, `expires_at = NOW() + 10m`) + `order_change_proposal_items` (saving optional `eta_minutes` in `promised_eta_at` for `PLACED` + `IMMEDIATE` `DELIVERY`, defaulting to `45m`); transitions to **`AWAITING_CUSTOMER_ITEM_APPROVAL`**; cancels `OP01` if `origin = PLACED`; schedules **`OP05_UNAVAILABLE_TIMEOUT`** (`+10m`).<br/>• **`REMOVE_AND_DELIVER_REST`:** Updates affected `order_item_snapshots` (`active_quantity = 0`, `line_status = 'REMOVED_UNAVAILABLE'`) & recalculates `items_subtotal_pkr` / `total_cod_due_pkr`. If `0` active items remain → **`CANCELLED`** (`SEL_OUT_OF_STOCK`, restoring any prior reservations 1-to-1). Otherwise: if **`PLACED`** (1-tap **"Remove item and accept"** `accept_remaining_if_placed = true`, requiring `eta_minutes` on `IMMEDIATE` `DELIVERY`), stops `OP01`, locks remaining `seller_listings ORDER BY id ASC FOR UPDATE`, reserves stock (`RESERVE`, `stock_reserved_at = NOW()`), schedules `OP07_MISSED_SLOT_CHECK` if `DELIVERY`, and transitions **`PLACED -> ACCEPTED`**; if `ACCEPTED`/`PREPARING`, reverses removed item's unreversed `RESERVE`/`RESERVE_ADJUST` strictly 1-to-1 (`RESTORE` for `RESERVE`; `RESTORE_ADJUST` with `m.operation_id` for `RESERVE_ADJUST`), increments `stock_qty`, stays in `ACCEPTED`/`PREPARING`.<br/>• **`CANCEL_ENTIRE_ORDER`:** Immediately **`CANCELLED`** (`SEL_OUT_OF_STOCK`), cancels `OP01`, restores stock 1-to-1 if `stock_reserved_at IS NOT NULL`. |
| `POST /api/v1/orders/{order_id}/unavailable-proposal/respond` | `FYP Mandatory` | `customer` owner | Allowed in **`AWAITING_CUSTOMER_ITEM_APPROVAL`** while `proposal.status = 'PENDING'`. Body: `{ "decision": "APPROVE|REJECT" }`. Cancels `OP05_UNAVAILABLE_TIMEOUT`.<br/>• **`APPROVE`:** Marks proposal `APPROVED`. If `origin_state == 'PLACED'`: reserves surviving/substituted `NUMERICAL` items (`ORDER BY id ASC FOR UPDATE` + `RESERVE` rows, `stock_reserved_at = NOW()`), schedules `OP07_MISSED_SLOT_CHECK` if `DELIVERY`, and moves **`-> ACCEPTED`** (if any item lacks stock at late approval, cleanly transitions **`-> CANCELLED`** with `SEL_OUT_OF_STOCK`). If `origin_state IN ('ACCEPTED', 'PREPARING')`: executes 1-to-1 `RESTORE`/`RESTORE_ADJUST` for removed/reduced items (`operation_id = proposal.id` on new `RESERVE_ADJUST` adds/replacements), updates `order_item_snapshots` (`active_*`), resumes **`ACCEPTED`** or **`PREPARING`**.<br/>• **`REJECT`:** Marks proposal `REJECTED`, transitions **`-> CANCELLED`** (`CUS_REJECTED_UNAVAILABLE_CHANGE`), restores stock 1-to-1 if `stock_reserved_at IS NOT NULL`. |
| `POST /api/v1/orders/{order_id}/modifications` | `FYP Stretch` | `customer` owner | Allowed ONLY in **`ACCEPTED`** when no active `PENDING` proposal exists (`uq_order_change_proposals_active`). Body: `{ "items": [{ "action": "SET_QTY|REMOVE|ADD", "source_listing_id": "...", "target_listing_id": "...", "new_quantity": "..." }], "reason_note": "..." }`. Transitions **`ACCEPTED -> MODIFICATION_REQUESTED`**, inserts `CUSTOMER_MODIFICATION` proposal + schedules **`D20_MODIFICATION_TIMEOUT`** (`+10m`). |
| `POST /api/v1/seller/orders/{order_id}/modifications/{proposal_id}/respond` | `FYP Stretch` | `seller` owner | Allowed in **`MODIFICATION_REQUESTED`**. Body: `{ "decision": "APPROVE|REJECT" }`. Cancels `D20_MODIFICATION_TIMEOUT`.<br/>• **`REJECT`:** Marks proposal `REJECTED`, restores **`ACCEPTED`** keeping original items & reservations untouched.<br/>• **`APPROVE` (`04` Sec 4.3, `05` v1.6):** Locks `seller_listings ORDER BY id ASC FOR UPDATE`; for increases/adds emits `RESERVE_ADJUST` (`operation_id = proposal_id`); for reductions/removals reverses each unreversed row strictly 1-to-1 (`RESTORE` with `operation_id = NULL` on `RESERVE`; `RESTORE_ADJUST` with `operation_id = m.operation_id` on `RESERVE_ADJUST`), increments `stock_qty`, and if reduced positive qty remains emits one fresh `RESERVE_ADJUST` (`quantity_delta = -new_qty`, `operation_id = proposal_id`); updates `order_item_snapshots` (`active_*`, `added_via_proposal_id`) + order COD totals; transitions **`-> ACCEPTED`**. |

### 8.3 Customer & Seller Cancellations, Interceptions & Handover Confirmation
| Method & Path | Tier | Role | Origin → Target States & Stock/Timer Behavior |
|---|---|---|---|
| `POST /api/v1/orders/{order_id}/cancel` | `FYP Mandatory` | `customer` owner | **Idempotent Replay:** If `order_status = 'CANCELLED'` and `cancellation_actor = 'CUSTOMER'`, returns `200 OK` without double-restoration.<br/>**Branch A — Free Cancel (`PLACED`, `ACCEPTED`, `MODIFICATION_REQUESTED`, `AWAITING_CUSTOMER_ITEM_APPROVAL`, OR any delivery order with `delivery_status = 'MISSED_SLOT_REVISED_ETA'`):** Cancels pending timers (`OP01`/`D20`/`OP05`/`OP07`); moves **`-> CANCELLED`** (`NOT_APPLICABLE_CANCELLED`, `NOT_FULFILLED_CANCELLED`; `CUS_CHANGED_MIND_PRE_PREP` or `CUS_MISSED_DELIVERY_SLOT`); if `stock_reserved_at IS NOT NULL AND stock_restored_at IS NULL`, restores all unreversed `RESERVE`/`RESERVE_ADJUST` rows strictly 1-to-1 and sets `stock_restored_at = NOW()`.<br/>**Branch B — Prep / Packed-Pickup Cancel (`PREPARING` or `READY_FOR_PICKUP`):** Checks `orders.prep_cancel_used = FALSE` (`409 PREP_CANCEL_ALREADY_USED` if `TRUE`); sets `prep_cancel_used = TRUE`, `prep_cancel_origin_state = order.order_status`, transitions **`-> PREP_CANCEL_REQUESTED`**, pauses 60s monitor (`order_monitor_states.escalation_paused_at = NOW()`), schedules **`OP03_PREP_CANCEL_SELLER`** (`+5m`). |
| `POST /api/v1/seller/orders/{order_id}/prep-cancel/respond` | `FYP Mandatory` | `seller` owner | Allowed in **`PREP_CANCEL_REQUESTED`**. Body: `{ "decision": "ACCEPT|REJECT", "note": "optional" }`. Cancels `OP03_PREP_CANCEL_SELLER`.<br/>• **`ACCEPT`:** Transitions **`-> CANCELLED`** (`CUS_PREP_CANCEL_APPROVED`), restores reserved stock 1-to-1 (`stock_restored_at = NOW()`).<br/>• **`REJECT`:** Transitions **`-> ADMIN_ESCALATED`** (`OP03_PREP_CANCEL_ADMIN` scheduled with `run_at = prep_cancel_requested_at + 20m`, keeping monitor paused until Admin resolves). |
| `POST /api/v1/seller/orders/{order_id}/emergency-cancel` | `FYP Mandatory` | `seller` owner | Allowed in **`ACCEPTED`** or **`PREPARING`**. Body: `{ "reason_code": "SEL_OUT_OF_STOCK|SEL_SHOP_CLOSED_UNAVAILABLE|SEL_DELIVERY_UNABLE|SEL_EMERGENCY_CANCEL", "note": "required" }`. Moves **`-> CANCELLED`**, cancels pending timers, restores all unreversed stock 1-to-1 (`stock_restored_at = NOW()`), updates rolling 30d seller reliability denominator/penalty. |
| `POST /api/v1/orders/{order_id}/dispatch-intercept` | `FYP Stretch` | `customer` owner | Allowed in **`OUT_FOR_DELIVERY`** (when not already in `DISPATCH_INTERCEPT_REQUESTED`). Moves **`-> DISPATCH_INTERCEPT_REQUESTED`**, schedules **`OP04_DISPATCH_INTERCEPT`** (`+5m`). |
| `POST /api/v1/seller/orders/{order_id}/dispatch-intercept/respond` | `FYP Stretch` | `seller` owner | Allowed in **`DISPATCH_INTERCEPT_REQUESTED`**. Body: `{ "decision": "STOP_DELIVERY|REJECT" }`. Cancels `OP04_DISPATCH_INTERCEPT`. `STOP_DELIVERY` → **`CANCELLED`** (`CUS_DISPATCH_INTERCEPTED`) + 1-to-1 stock restore; `REJECT` → **`OUT_FOR_DELIVERY`** (continues transit). |
| `POST /api/v1/orders/{order_id}/confirm-received` | `FYP Mandatory` | `customer` owner | Allowed in **`DELIVERED_PENDING_CONFIRM`** (idempotent `200 OK` if already `COMPLETED`). Transitions **`DELIVERED_PENDING_CONFIRM -> COMPLETED`** (`completed_at = NOW()`), **keeping `issue_window_ends_at` untouched** (`AC-6.2`) so complaints/COD disputes remain open until 2 hours post-handover; review unlocks only if `complaint_open = FALSE`. |

---

## 9. Disputes, Evidence Files, Verified Reviews & Notifications

| Method & Path | Tier | Auth / Role | Summary |
|---|---|---|---|
| `POST /api/v1/disputes/evidence/upload-url` | `FYP Mandatory` | Auth (`customer`\|`seller`) | Validates MIME (`image/jpeg`, `image/png`, `image/webp`, `application/pdf`) & size (`<= 5 MB`); issues 5-min signed upload URL in private `dispute-evidence` bucket |
| `POST /api/v1/orders/{order_id}/complaints` | `FYP Mandatory` | Auth (`customer` owner) | Allowed when `order_status IN ('DELIVERED_PENDING_CONFIRM', 'COMPLETED')` AND `NOW() <= issue_window_ends_at`. Inserts `order_complaints` + optional `dispute_evidence_files`, sets **`orders.complaint_open = TRUE`**, notifies seller & admin |
| `POST /api/v1/orders/{order_id}/cod-discrepancy` | `FYP Mandatory` | Auth (`customer` owner) | Allowed within `issue_window_ends_at` when no `cod_discrepancies` exists yet (`409 COD_DISCREPANCY_ALREADY_EXISTS` if one exists). Body: `{ "claimed_cash_pkr": "450.00", "description": "string" }` + optional evidence. Inserts `cod_discrepancies` (`reported_by_role = 'customer'`) + optional `dispute_evidence_files`; sets `orders.payment_status = 'DISCREPANCY_REPORTED'` |
| `POST /api/v1/orders/{order_id}/cod-discrepancy/customer-note` | `FYP Mandatory` | Auth (`customer` owner) | Allowed within `issue_window_ends_at` on an existing seller-filed `cod_discrepancies` row (`reported_by_role = 'seller'`). Appends customer note text on the same `cod_discrepancies` row + optional `dispute_evidence_files` |
| `POST /api/v1/complaints/{complaint_id}/seller-response` | `FYP Mandatory` | Auth (`seller` owner of complaint's order) | Allows seller to attach text response (`seller_response`) and upload `dispute_evidence_files` while `OPEN` / `UNDER_ADMIN_REVIEW` |
| `GET /api/v1/disputes/evidence/{evidence_id}/signed-url` | `FYP Mandatory` | Auth (Order customer/seller OR admin) | Verifies caller is a party on the linked order or an Admin, then returns a **5-min (`300s`) signed download URL** via `SUPABASE_SERVICE_ROLE_KEY` |
| `DELETE /api/v1/disputes/evidence/{evidence_id}` | `FYP Mandatory` | Auth (Uploader only, while dispute `OPEN`) | Deletes caller's `dispute_evidence_files` row (`Evidence Append/Remove` tier — zero `UPDATE` privilege) |
| `POST /api/v1/orders/{order_id}/review` | `FYP Mandatory` | Auth (`customer` owner) | Lock order **`seller_profiles FOR UPDATE` → `orders FOR UPDATE`** (Sec 9.1); validates `COMPLETED`, `complaint_open = FALSE`, no duplicate review; inserts `reviews` & increments `rating_count`/`rating_sum` |
| `GET /api/v1/notifications` | `FYP Mandatory` | Auth (Any role) | Paginated (`<= 30`) feed filtered by `user_id = caller.id` and optional `?target_role=customer|seller|operational_admin|super_admin` (`unread_count` included) |
| `PATCH /api/v1/notifications/{notification_id}/read` | `FYP Mandatory` | Auth (Recipient owner) | Sets `is_read = TRUE, read_at = NOW()` via column-restricted `UPDATE (is_read, read_at)` |
| `POST /api/v1/notifications/read-all` | `FYP Mandatory` | Auth (Recipient owner) | Marks all caller notifications (`?target_role=`) read (`is_read = TRUE, read_at = NOW()`) |

### 9.1 Verified Review Transaction & Lock-Order Contract (`POST /api/v1/orders/{order_id}/review`)
Preserves canonical lock rank `seller_profiles (2) → orders (3)` (`Sec 2.4`), serializing cleanly with `POST /api/v1/account/deletion-request` (`1 → 2`) and never creating `orders ↔ seller_profiles` lock cycles:
1. **Unlocked Seller ID Lookup:** Execute `SELECT seller_id FROM public.orders WHERE id = :order_id` **without row locks**. If missing, return `404 RESOURCE_NOT_FOUND`.
2. **Begin `READ COMMITTED` Transaction & Lock `seller_profiles` FIRST:**
   `SELECT id FROM public.seller_profiles WHERE id = :seller_id FOR UPDATE;`
3. **Lock `orders` SECOND:**
   `SELECT id, customer_id, seller_id, order_status, complaint_open FROM public.orders WHERE id = :order_id FOR UPDATE;`
4. **Post-Lock Revalidation (All Checks Executed While Holding Both Locks):**
   - Verify `order.seller_id == :seller_id` (always true because `seller_id` on `orders` is immutable).
   - Verify ownership: `order.customer_id == current_user.id` (else `403 RESOURCE_OWNERSHIP_DENIED`).
   - Verify completion: `order.order_status == 'COMPLETED'` (else `409 INVALID_STATE_TRANSITION`).
   - Verify complaint gate: `order.complaint_open == FALSE` (else `409 REVIEW_BLOCKED_COMPLAINT_OPEN`).
   - Verify uniqueness: check `NOT EXISTS (SELECT 1 FROM public.reviews WHERE order_id = :order_id)` (else `409 REVIEW_ALREADY_SUBMITTED`, backed by `reviews.order_id UNIQUE`).
5. **Atomic Write & Commit:** Insert `public.reviews` (`rating: 1..5`, `moderation_status = 'PUBLISHED'`), update `public.seller_profiles SET rating_count = rating_count + 1, rating_sum = rating_sum + :rating, updated_at = NOW() WHERE id = :seller_id`, and commit (`201 Created`).

---

## 10. Admin Web Dashboard APIs (`operational_admin` vs. `super_admin`)

All endpoints below require an active **`operational_admin`** or **`super_admin`** role in PostgreSQL `user_roles`; endpoints marked **`super_admin` ONLY** immediately return **`403 FORBIDDEN_ROLE`** for `operational_admin`. Every decision writes an immutable **`admin_audit_logs`** row and transactional **`notifications`** + **`notification_outbox`** records inside the same DB transaction.

| Method & Path | Tier | Required Admin Role | Summary & Side Effects |
|---|---|---|---|
| `GET /api/v1/admin/sellers/verification-queue` | `FYP Mandatory` | `operational_admin` \| `super_admin` | Lists `PENDING_VERIFICATION` / `ADDITIONAL_VERIFICATION_REQUIRED` / `ON_HOLD` sellers |
| `GET /api/v1/admin/sellers/verification-requests/{request_id}` | `FYP Mandatory` | `operational_admin` \| `super_admin` | Returns verification submission + **5-min signed URLs** for private `seller_verification_documents` |
| `POST /api/v1/admin/sellers/verification-requests/{request_id}/decision` | `FYP Mandatory` | `operational_admin` \| `super_admin` | Body: `{ "decision": "APPROVE|REJECT|REQUEST_ADDITIONAL|HOLD", "reason": "..." }`. Updates request (`APPROVED`/`REJECTED`) & `seller_profiles.verification_status` (`VERIFIED_ACTIVE`/`REJECTED`/`ADDITIONAL_VERIFICATION_REQUIRED`/`ON_HOLD`) |
| `GET /api/v1/admin/orders/escalations` | `FYP Mandatory` | `operational_admin` \| `super_admin` | Lists `order_status = 'ADMIN_ESCALATED'` ordered by `OP03_PREP_CANCEL_ADMIN.run_at ASC` (SLA countdown) |
| `POST /api/v1/admin/orders/{order_id}/prep-cancel/resolve` | `FYP Mandatory` | `operational_admin` \| `super_admin` | Allowed in **`ADMIN_ESCALATED`**. Cancels `OP03_PREP_CANCEL_ADMIN`.<br/>• `APPROVE_CANCEL` → **`CANCELLED`** (`CUS_PREP_CANCEL_APPROVED`), restores stock 1-to-1, notifies both.<br/>• `DENY_CANCEL` → returns order strictly to **`prep_cancel_origin_state`** (`PREPARING` or `READY_FOR_PICKUP`), clears `escalation_paused_at` and adds elapsed pause duration to `preparing_paused_seconds`/`pickup_paused_seconds`, and **notifies BOTH Customer and Seller (`AC-6.3`)** |
| `GET /api/v1/admin/orders/monitoring` | `FYP Stretch` | `operational_admin` \| `super_admin` | Delayed/overdue filter tabs via `order_monitor_states`: `?tab=accepted_gt_30m\|preparing_gt_60m\|dispatched_gt_3h\|pickup_ready_gt_2h\|discrepancy_gt_24h` |
| `GET /api/v1/admin/complaints` | `FYP Mandatory` | `operational_admin` \| `super_admin` | Lists `order_complaints` (`?status=OPEN|UNDER_ADMIN_REVIEW|...`) with order snapshots & signed evidence links |
| `POST /api/v1/admin/complaints/{complaint_id}/resolve` | `FYP Mandatory` | `operational_admin` \| `super_admin` | Sets `RESOLVED_DISMISSED` \| `RESOLVED_SELLER_REMEDY` \| `RESOLVED_SELLER_HOLD`; re-checks remaining open complaints on order and sets **`orders.complaint_open = FALSE`** (unlocking customer verified review!) + inserts `moderation_actions` if hold/warning chosen |
| `GET /api/v1/admin/cod-discrepancies` | `FYP Mandatory` | `operational_admin` \| `super_admin` | Lists `cod_discrepancies` (`DISCREPANCY_REPORTED` / `UNDER_ADMIN_INVESTIGATION`) |
| `POST /api/v1/admin/cod-discrepancies/{discrepancy_id}/resolve` | `FYP Mandatory` | `operational_admin` \| `super_admin` | Body: `{ "verdict": "RESOLVED_ADJUSTED|RESOLVED_CONFIRMED", "admin_adjusted_cash_pkr": "...", "notes": "..." }` (`admin_adjusted_cash_pkr` required `NOT NULL` when `verdict = 'RESOLVED_ADJUSTED'`, else `422 VALIDATION_ERROR`). Updates both `cod_discrepancies` and `orders.payment_status` atomically |
| `GET /api/v1/admin/failed-handovers/pending` | `FYP Mandatory` | `operational_admin` \| `super_admin` | Lists `FAILED_HANDOVER` orders with `failed_handover_admin_status = 'PENDING_REVIEW'` |
| `POST /api/v1/admin/failed-handovers/{order_id}/verify` | `FYP Mandatory` | `operational_admin` \| `super_admin` | Locks **`user_profiles` (customer) `FOR UPDATE` FIRST → `orders` `FOR UPDATE`** (Rank `1 → 3`). Sets `VERIFIED_CUSTOMER_CAUSED` \| `DISMISSED`. If `VERIFIED_CUSTOMER_CAUSED`, counts rolling 30d `VERIFIED_CUSTOMER_CAUSED` rows (`ix_orders_op09_30d`); when **`>= 3`**, sets `user_profiles.failed_handover_review_needed = TRUE` (flags manual review queue — **never auto-bans**) |
| `GET /api/v1/admin/customers/op09-review-queue` | `FYP Stretch` | `operational_admin` \| `super_admin` | Lists customers with `failed_handover_review_needed = TRUE` (`AC-7.1`) |
| `POST /api/v1/admin/moderation/actions` | `FYP Mandatory` | Matrix-Checked | Locks **`user_profiles` `FOR UPDATE` FIRST → `seller_profiles` `FOR UPDATE`** (Rank `1 → 2`). Creates `moderation_actions` + `admin_audit_logs`, updates `user_profiles`/`seller_profiles`, and logs `ACCOUNT_RESTRICTED` or `ACCOUNT_BANNED` in `user_security_events` atomically. **Allowed for `operational_admin`:** `DISMISSED_NO_ACTION`, `FORMAL_WARNING`, `TEMP_CUSTOMER_RESTRICTION` (`duration_days` **`1..14`**), `TEMP_SELLER_HOLD`, `REINSTATED`. **Strictly `super_admin` ONLY (`403` otherwise):** `INDEFINITE_SUSPENSION`, `PERMANENT_BAN` *(plus post-commit Supabase Auth user disable)*. Clears `failed_handover_review_needed = FALSE` if `trigger_source = 'OP09_3_FAILED_HANDOVERS'` |
| `POST /api/v1/admin/listings/{listing_id}/moderate` | `FYP Mandatory` | `operational_admin` \| `super_admin` | Sets `seller_listings.moderation_status` (`ACTIVE` \| `HIDDEN_BY_ADMIN` \| `DELISTED_BY_ADMIN`) |
| `POST /api/v1/admin/reviews/{review_id}/moderate` | `FYP Mandatory` | `operational_admin` \| `super_admin` | Locks `seller_profiles FOR UPDATE` first (canonical Rank `2`), sets `reviews.moderation_status` (`PUBLISHED` \| `HIDDEN_BY_ADMIN`), and recalculates `seller_profiles.rating_count`/`rating_sum` atomically |
| `GET /api/v1/admin/global-product-suggestions` | `FYP Mandatory` | `operational_admin` \| `super_admin` | Lists seller-submitted `PENDING` global library suggestions |
| `POST /api/v1/admin/global-product-suggestions/{id}/decision` | `FYP Mandatory` | `operational_admin` \| `super_admin` | `APPROVE` (creates `global_products` + v1 `global_product_versions`, links suggestion) or `REJECT` |
| `POST /api/v1/admin/global-products` & `PATCH /api/v1/admin/global-products/{id}` | `FYP Mandatory` | `operational_admin` \| `super_admin` | Creates/updates single `global_products` (`current_version += 1`) and appends immutable `global_product_versions` snapshot (**never overwrites seller prices/titles/stock**) |
| `POST /api/v1/admin/global-products/bulk-update` | `FYP Stretch` | **`super_admin` ONLY** | Bulk structural edits across `global_products` + `global_product_versions` (`403 FORBIDDEN_ROLE` for `operational_admin`) |
| `GET/POST/DELETE /api/v1/admin/users` | `FYP Mandatory` | **`super_admin` ONLY** | Lists admin accounts; creates (`Supabase Admin SDK` + `user_roles`) or revokes `operational_admin` accounts |
| `GET/PATCH /api/v1/admin/platform-settings` | `FYP Mandatory` | **`super_admin` ONLY** | Reads/updates singleton `platform_settings` (`weight_distance + weight_rating + weight_reliability == 1.000`, radii, `default_commission_rate_bps`, `default_platform_fee_pkr`) |
| `POST/PATCH /api/v1/admin/cities` & `/areas` & `/marketplace-categories` | `FYP Mandatory` | **`super_admin` ONLY** | Activates/edits multi-city expansion (`D-30`), curated `faisalabad_areas`, and top-level `marketplace_categories` |
| `GET /api/v1/admin/audit-logs` | `FYP Mandatory` | **`super_admin` ONLY** | Paginated read-only `admin_audit_logs` feed |

---

## 11. Background Worker Contracts (8 Timers, 5 Flag Monitors, Outbox Dispatcher)

All background tasks connect strictly as **`sabziwala_api_role`** under Supavisor `:6543` and run inside the single logical worker process (`ENABLE_IN_PROCESS_WORKER=false` by default in API workers; single-host `fcntl.flock` lockfile guard `/tmp/sabziwala_worker.lock` per `04` Sec 4.5–4.6).

### 11.1 Scheduled State-Changing Timers (`scheduled_jobs`, Polled Every 5–10s, Zero Schema Changes)
- **Cross-Document Source-of-Truth Alignment (`ADR-TIMER-LOCK-01` — Option A Applied to `04` v2.9 Sec 4.6):**
  - Per authorized decision **`ADR-TIMER-LOCK-01` Option A**, `docs/04_TECHNICAL_ARCHITECTURE.md` (`v2.9`, Section 4.6) and Section 11.1 below enforce the **identical** single timer execution sequence: **Unlocked Candidate Discovery (`Tx 0`) → `orders FOR UPDATE` (Rank `3`) → `scheduled_jobs FOR UPDATE` (Rank `4`)**.
  - **Explicit Prohibition:** Holding `FOR UPDATE` / `FOR UPDATE SKIP LOCKED` on `scheduled_jobs` while acquiring `orders FOR UPDATE` is strictly prohibited across all worker code paths, eliminating AB-BA deadlocks with manual order transitions (`Sec 8`, `Sec 10`). All other `04` Sec 4.6 invariants (single logical worker, immutable `run_at`, mutable `next_retry_at`, `ix_scheduled_jobs_due`, `Tx 1`/`Tx 2` separation, and crash recovery) remain unchanged.
- **Deadlock-Free Discovery & Execution Pattern (Sole Authorized Pattern, Rank `3 → 4 → [5 → 6]`):**
  1. **Unlocked Candidate Discovery (`Tx 0`, Read-Only):**
     `SELECT id, order_id, job_type FROM public.scheduled_jobs WHERE status = 'PENDING' AND next_retry_at <= NOW() ORDER BY next_retry_at ASC, id ASC LIMIT 50;`
     *(Plain `SELECT` retaining **zero** row locks; single logical worker process ensures no competing timer executors.)*
  2. **Execution Transaction (`Tx 1`, Explicit `READ COMMITTED` per candidate `(job_id, order_id)`):**
     - **Lock `orders` FIRST (Rank `3`):** `SELECT * FROM public.orders WHERE id = :order_id FOR UPDATE;`
     - **Lock `scheduled_jobs` SECOND (Rank `4`):** `SELECT * FROM public.scheduled_jobs WHERE id = :job_id FOR UPDATE;`
     - **Post-Lock Revalidation:**
       - Verify `job.status == 'PENDING' AND job.next_retry_at <= NOW()`. If a concurrent manual request already set `job.status` to `'CANCELLED'`/`'EXECUTED'` (or rescheduled it), commit cleanly as a no-op.
       - Revalidate `order.order_status` (and `delivery_status` / `missed_slot_flag_count` for `OP07`) against the timer's required origin condition. If the order already transitioned away manually, set `scheduled_jobs.status = 'CANCELLED', cancelled_at = NOW()` and commit cleanly.
       - Otherwise execute the atomic state transition (acquiring `seller_listings ORDER BY id ASC FOR UPDATE` [Rank `5`] and emitting 1-to-1 `stock_movements` reversals [Rank `6`] where applicable), append `order_status_history` + bilingual `notifications` + `notification_outbox`, and set `scheduled_jobs.status = 'EXECUTED', executed_at = NOW()`. **Commit `Tx 1`.**
- **Two-Transaction Failure Recording (`Tx 2`), Separate `23505` Classification Tx & Crash Recovery:**
  - **Ordinary Failures (Non-`23505`):** On exception inside `Tx 1`, explicitly **roll back `Tx 1`** (discarding all partial order/ledger mutations and releasing locks). Open short **`Tx 2`** (`READ COMMITTED`), lock **`SELECT * FROM public.scheduled_jobs WHERE id = :job_id FOR UPDATE`** *(single-table lock only; never acquires `orders` or inverts lock order)*, re-verify `job.status == 'PENDING'` (so any concurrent manual cancellation to `'CANCELLED'` is never overwritten), and update according to the retry/permanent policy below.
  - **Separate Post-Rollback `23505` (`unique_violation`) Classification Transaction (Canonical `orders → scheduled_jobs` Lock Order):** Because single-table `Tx 2` locks only `scheduled_jobs`, inspecting order/target state on a `23505` MUST NOT happen inside `Tx 2`. Instead, execute the following separate canonical sequence:
    1. **Roll back `Tx 1`.**
    2. **Open a separate classification transaction** (`READ COMMITTED`).
    3. **Lock `orders` FIRST (Rank `3`):** `SELECT * FROM public.orders WHERE id = :order_id FOR UPDATE;`
    4. **Lock `scheduled_jobs` SECOND (Rank `4`):** `SELECT * FROM public.scheduled_jobs WHERE id = :job_id FOR UPDATE;`
    5. **Recheck `job.status == 'PENDING'`** immediately (if a concurrent manual operation already moved it to `'CANCELLED'`/`'EXECUTED'`, commit cleanly as a no-op so concurrent cancellation is never overwritten).
    6. **Inspect the violating `23505` constraint** and verify whether the intended domain outcome is already satisfied (e.g., idempotent `notification_outbox.idempotency_key`, `notifications.idempotency_key`, or `uq_scheduled_jobs_active_order_type` where `ON CONFLICT DO NOTHING` / prior commit already established the target record/state).
    7. **If satisfied:** resolve the job cleanly (`scheduled_jobs.status = 'EXECUTED'` or `'CANCELLED'`, `executed_at`/`cancelled_at = NOW()`) and commit.
    8. **Otherwise classify the failure:**
       - If **permanent** (unresolvable `23505` where the target domain outcome is NOT satisfied): increment `attempts = attempts + 1`, set **`status = 'FAILED'`**, record truncated `last_error`, preserve `run_at`, emit **`CRITICAL_TIMER_JOB_FAILED`**, and commit inside this classification transaction.
       - If **retryable** (transient conflict not yet resolved): **roll back the classification transaction** and delegate to the existing single-table **`Tx 2`** failure-recording path above (so the retry counter/backoff schedule applies cleanly without expanding `Tx 2` lock scope).
  - **Abrupt Crash Recovery:** Because `Tx 0` holds no lock or persistent lease and `Tx 1` is atomic, an abrupt worker crash (`SIGKILL`/OOM) rolls back `Tx 1` in PostgreSQL; the job remains `status = 'PENDING'` with `next_retry_at <= NOW()` and is automatically rediscovered on the next restart poll.
- **Timer Failure Classification & Retry Policy (`run_at` Immutable, `next_retry_at` Mutable, 5 Total Attempts):**
  - **Immutable SLA Timestamp vs. Mutable Poll Timestamp:** `scheduled_jobs.run_at` is **strictly immutable** after creation (preserving original SLA audit timestamp); retries modify only `next_retry_at`, `attempts`, `last_error`, and `status`.
  - **Five Total Attempts (`max_attempts = 5` Default: 1 Initial Attempt + 4 Retries) & Exact Retry Schedule:**
    Jobs start with `attempts = 0`. In `Tx 2`, every handled failure computes `attempts_next = attempts + 1` and stores truncated `last_error`:
    - **Failure after Attempt 1 (initial execution, `attempts: 0 → 1`):** Retry #1 scheduled at `next_retry_at = NOW() + INTERVAL '10 seconds'` (`10s`).
    - **Failure after Attempt 2 (retry #1, `attempts: 1 → 2`):** Retry #2 scheduled at `next_retry_at = NOW() + INTERVAL '30 seconds'` (`30s`).
    - **Failure after Attempt 3 (retry #2, `attempts: 2 → 3`):** Retry #3 scheduled at `next_retry_at = NOW() + INTERVAL '60 seconds'` (`60s`).
    - **Failure after Attempt 4 (retry #3, `attempts: 3 → 4`):** Retry #4 scheduled at `next_retry_at = NOW() + INTERVAL '120 seconds'` (`120s`).
    - **Failure after Attempt 5 (retry #4, `attempts: 4 → 5`, `attempts_next >= max_attempts`):** No further retry; transition `scheduled_jobs.status = 'FAILED'`, preserve `run_at`, and emit critical alert **`CRITICAL_TIMER_JOB_FAILED`**.
  - **Retryable (Transient) Failures:** PostgreSQL SQLSTATEs `40001` (`serialization_failure`), `40P01` (`deadlock_detected`), `55P03` (`lock_not_available`), `57014` (`query_canceled` / statement timeout), `08*` (`connection_exception` / Supavisor `:6543` pooler disconnect), `53300` (`too_many_connections`), `57P01`/`57P02`/`57P03` (server/pooler shutdown or restart), plus transient driver/network/IO/timeout exceptions before commit. Handled in single-table `Tx 2` according to the 5-attempt (`10s → 30s → 60s → 120s`) schedule above.
  - **SQLSTATE & Idempotency-Aware Permanent Failure Classification:**
    - **Do NOT blindly treat every `IntegrityError` (PostgreSQL SQLSTATE Class `23`) as permanent without checking the operation's idempotency behavior:** Any **`23505` (`unique_violation`)** MUST be routed through the separate post-rollback canonical classification transaction (`orders FOR UPDATE` → `scheduled_jobs FOR UPDATE`) described above (alongside `ON CONFLICT DO NOTHING` on idempotent outbox/notification writes) before deciding whether to resolve cleanly, retry via `Tx 2`, or mark `FAILED`.
    - **Truly Permanent (Non-Retryable) Failures:** Unresolvable `23505` conflicts verified in the classification transaction where target domain state is NOT satisfied, **`23514` (`check_violation` — e.g., `chk_orders_state_matrix`, `chk_seller_listings_stock_invariant`, `chk_stock_movements_delta_sign`)**, **`23502` (`not_null_violation`)**, **`23503` (`foreign_key_violation`)**, **`P0001` (`raise_exception` from deterministic domain triggers such as `fn_validate_stock_movement_reversal` already-reversed / append-only errors)**, unknown `job_type`, corrupt/missing required `payload_json` keys, or unrecoverable application bugs.
    - On permanent errors: Do **not** schedule further retries; increment `attempts = attempts + 1`, set **`status = 'FAILED'`**, record `last_error`, preserve `run_at`, and emit **`CRITICAL_TIMER_JOB_FAILED`** (either inside the `23505` classification transaction for unresolvable `23505`, or in single-table `Tx 2` for all other permanent failures).
  - **Terminal `FAILED` Behavior:** `ix_scheduled_jobs_due` (`WHERE status = 'PENDING'`) stops polling the job, leaving `orders` uncorrupted in its last committed state. Worker emits critical operational alert (`CRITICAL_TIMER_JOB_FAILED` with `job_id`, `order_id`, `job_type`, `attempts`, `sqlstate`, `last_error`); affected orders remain visible in Admin stuck-order monitors (`order_monitor_states`) and escalations for manual operational intervention or post-fix CLI re-queue (`status = 'PENDING', next_retry_at = NOW(), attempts = 0`).

| `job_type` | Origin Condition (`orders FOR UPDATE` → `scheduled_jobs FOR UPDATE`) | Atomic Expiry Action |
|---|---|---|
| `OP01_SELLER_RESPONSE` | `order_status = 'PLACED'` | `EXPIRED_NO_RESPONSE` (`NOT_APPLICABLE_CANCELLED`, `NOT_FULFILLED_CANCELLED`, `SYS_SELLER_RESPONSE_TIMEOUT`) + notify both |
| `D20_MODIFICATION_TIMEOUT` | `order_status = 'MODIFICATION_REQUESTED'` | Mark `CUSTOMER_MODIFICATION` proposal `EXPIRED`; resume `ACCEPTED` keeping original snapshot/stock + notify customer |
| `OP05_UNAVAILABLE_TIMEOUT` | `order_status = 'AWAITING_CUSTOMER_ITEM_APPROVAL'` | Mark `UNAVAILABLE_ASK_FIRST` proposal `EXPIRED`; **`CANCELLED`** (`CUS_NO_RESPONSE_UNAVAILABLE_TIMEOUT`); restore stock 1-to-1 (`Rank 5 → 6`) if `stock_reserved_at IS NOT NULL` |
| `OP03_PREP_CANCEL_SELLER` | `order_status = 'PREP_CANCEL_REQUESTED'` | Transition **`ADMIN_ESCALATED`**; schedule `OP03_PREP_CANCEL_ADMIN` (`run_at = prep_cancel_requested_at + 20m`); notify Admin |
| `OP03_PREP_CANCEL_ADMIN` | `order_status = 'ADMIN_ESCALATED'` | Transition **`CANCELLED`** (`CUS_PREP_CANCEL_TIMEOUT`); restore stock 1-to-1 (`Rank 5 → 6`, `stock_restored_at = NOW()`); log Admin SLA breach + notify both |
| `OP04_DISPATCH_INTERCEPT` | `order_status = 'DISPATCH_INTERCEPT_REQUESTED'` | Resume **`OUT_FOR_DELIVERY`** (non-cancellable in transit) + notify customer |
| `OP07_MISSED_SLOT_CHECK` | `fulfilment_type = 'DELIVERY'`, `order_status IN ('ACCEPTED','PREPARING','OUT_FOR_DELIVERY')`, `missed_slot_flag_count < 2` | Set `delivery_status = 'MISSED_SLOT_REVISED_ETA'`, `missed_slot_flag_count += 1`; notify seller (Revised ETA prompt) + customer (free cancel unlocked) |
| `OP06_HANDOVER_AUTOCOMPLETE` | `order_status IN ('DELIVERED_PENDING_CONFIRM', 'COMPLETED')` | If still `DELIVERED_PENDING_CONFIRM`: transition **`COMPLETED`** (`completed_at = NOW()`), close 2h issue window, notify customer (review unlocked if `complaint_open = FALSE`). If already `COMPLETED` (early customer confirmation): mark job `EXECUTED` cleanly and notify review-unlock / window closure if `complaint_open = FALSE` without overwriting `completed_at` |

### 11.2 60-Second Periodic Flag Monitors (`order_monitor_states`)
Executes every `60s` inside **one short transaction** guarded by `SELECT pg_catalog.pg_try_advisory_xact_lock(pg_catalog.hashtext('sabziwala_60s_sweep'));` (transaction-scoped, safe with Supavisor `:6543`):
1. **Stuck Accepted (`> 30m`):** `order_status = 'ACCEPTED'` past `COALESCE(scheduled_slot_start, accepted_at) + 30m` & `accepted_warned_at IS NULL` → stamp `accepted_warned_at = NOW()`, enqueue reminder.
2. **Stuck Preparing (`> 60m` active prep, excluding `preparing_paused_seconds`):** `order_status = 'PREPARING'` & `preparing_warned_at IS NULL` → stamp `preparing_warned_at = NOW()`.
3. **Stuck Out for Delivery (`> 3h`):** `order_status = 'OUT_FOR_DELIVERY'` past `dispatched_at + 3h` & `dispatched_warned_at IS NULL` → stamp `dispatched_warned_at = NOW()`.
4. **Pickup No-Show (`2h` post-ready OR `shop_close_time` excluding `pickup_paused_seconds`, + `60m` Admin flag):** `order_status = 'READY_FOR_PICKUP'` → stamp `pickup_noshow_prompted_at` (prompts Seller to log `FAILED_HANDOVER`), then `+60m` later stamp `pickup_admin_flagged_at`.
5. **Overdue COD Discrepancy (`> 24h`):** `cod_discrepancies.status = 'DISCREPANCY_REPORTED'` past `created_at + 24h` & `discrepancy_overdue_flagged_at IS NULL` → stamp `discrepancy_overdue_flagged_at = NOW()`.

### 11.3 Notification Outbox Dispatcher (`notification_outbox`, Polled Every 2–5s)
- **Single Active, Sequential, Non-Overlapping Dispatcher Loop (Zero Schema Changes):**
  - Consistent with the single logical worker process (`04` Sec 4.5–4.6, guarded by `/tmp/sabziwala_worker.lock`), outbox dispatching MUST run inside **strictly one active, sequential, non-overlapping loop** (e.g., an async `while True:` loop that awaits full cycle completion before sleeping `2–5s`; never spawn concurrent timer callbacks, background worker pools, or multiple dispatcher replicas).
  - **Strict Cycle Serialization Invariant:** Because `Tx A` commits and releases DB locks before external HTTP calls (leaving `notification_outbox.status = 'PENDING'` with no extra claim/lease columns), **the next batch MUST NOT be claimed until ALL external FCM dispatches AND ALL `Tx B` outcome updates for the current batch have finished and committed**. This strictly prevents double-claiming and duplicate push notifications across poll cycles without schema changes.
- **`Tx A` (Claim Batch & Commit Immediately):** `SELECT id, notification_id, idempotency_key, target_user_id, target_role, payload_json, attempts FROM public.notification_outbox WHERE status = 'PENDING' AND next_retry_at <= NOW() ORDER BY next_retry_at ASC LIMIT 50 FOR UPDATE SKIP LOCKED;` — commit/close `Tx A` **before** calling FCM.
- **External FCM Dispatch (No Open DB Tx):** HTTP POST with bounded timeouts (`connect <= 2s`, `read <= 5s`), payload carrying `notification_id` + `idempotency_key` + `target_role` + `deep_link_route` for client-side deduplication.
- **`Tx B` (Outcome):** On success set `status = 'SENT', sent_at = NOW()`; on invalid token deactivate `user_device_tokens.is_active = FALSE`; on retryable failure increment `attempts`, set exponential `next_retry_at` (`+10s`, `+30s`, `+60s`), or mark `status = 'FAILED'` at `attempts >= 5` without affecting `notifications` or `orders`. **Only after `Tx B` commits for every row in the claimed batch may the loop sleep and claim the next batch.**

---

## 12. Approval Status & Explicit Baseline Dependency Report

- **Approval Status:** `PROPOSED` (`v1.5`) — **Reviewed Sections 3.1 & 11.1 (alongside `04` v2.9 Section 4.6) are technically accepted.** Kept `PROPOSED` until your formal document approval process completes across the full document set; no further specification refinements are needed before implementation verification.
- **Explicit Dependency Report (`04` v2.9 & `05` v1.7):**
  1. **`docs/05_DATABASE_ERD.md` (`v1.7` — Locked):** **Zero unresolved schema dependencies.** No new tables, columns, indexes, triggers, or role/privilege changes are required for `v1.4` (including keyset anonymization reconciliation, which uses existing `user_profiles.anonymized_at`, `seller_profiles`, and `seller_verification_documents.storage_path`). The 6 `sabziwala_api_role` PostgreSQL integration tests remain **`EXECUTION PENDING`** until a PostgreSQL/Supabase instance is provisioned.
  2. **`docs/04_TECHNICAL_ARCHITECTURE.md` (`v2.9` — Erratum `ADR-TIMER-LOCK-01` Section 4.6 Technically Accepted):** Section 4.6 of `04` matches `06` v1.4 Section 11.1 (`Tx 0` unlocked discovery → `orders FOR UPDATE` → `scheduled_jobs FOR UPDATE`, separate post-rollback `23505` classification transaction, and single-table `Tx 2`). Zero other sections, technologies, or product lifecycle rules were changed.
- **File Location:** `docs/06_API_SPECIFICATIONS.md`
