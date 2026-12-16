# Sabzi Wala — Project Progress

**Last done:** Merged Milestone M12 (`task-m12-admin-web-scaffold`) into `main` (`469d55f`), deleted the local merged branch, and completed Milestone M13 (Admin Web: Seller verification queue + 5-min signed-URL document viewer, global library suggestions, listing/review moderation, and both M12 auth follow-ups in `admin/` — MEDIUM risk) on branch `task-m13-admin-verification-moderation` — **READY TO MERGE** (`Reviewer: CONDITIONAL PASS` static review + parent-verified `cd admin; npm test -- --run` `8/8` files / `63/63` tests passed, `cd admin; npm run build` clean; `Auditor` skipped per MEDIUM risk calibration).
**Next:** Review and merge `task-m13-admin-verification-moderation` into `main`, then start Milestone M14 (Admin Web: Prep-cancel escalations, complaints, COD discrepancies, and failed-handover review — MEDIUM risk).
**Blockers:** None.

---

## Phases & Checklists

### Phase 0 — Spec Alignment & Project Setup
- [x] Task 0: Apply 7 doc alignment edits & bump `05` → `v1.7`, `06` → `v1.5`
- [x] Task 1: Create `backend/`, `mobile/`, `admin/`, `tests/`, `PROGRESS.md`, `BUILD_CHEATSHEET.md`, `.gitignore`, `.env.example`

### Phase 1 — Milestone 1: Database & FastAPI Backend (`03` §7.1)
- [x] Run PostgreSQL migrations (`05` v1.7 — 37 tables, RLS, `sabziwala_api_role`, `SECURITY DEFINER` trigger)
- [x] Run 6-part `sabziwala_api_role` integration test suite
- [x] Bootstrap FastAPI app, Auth/JWT/RBAC, Haversine discovery, & rate limiting *(Task 1A + Task 1B complete)*
- [x] Implement Seller onboarding, catalogue, dual stock, & Cart endpoints
- [x] Implement atomic Checkout (`Idempotency-Key`, 3-order cap), 16-state Order Engine, COD Handover, & Disputes
- [x] Implement Background Worker (timer poller, notification outbox/FCM, 60s monitor sweep) & Admin APIs

### Phase 2 — Milestone 2: React Admin Web Dashboard (`03` §7.1)
- [x] Admin login (`operational_admin` & `super_admin` role gating)
- [x] Seller verification queue & document viewer (5-min signed URLs)
- [x] Global library suggestions/approvals & listing/review moderation
- [ ] Prep-cancel escalations, complaints, COD discrepancies, & failed-handover review
- [ ] Super-Admin user management, platform settings, cities/areas, & audit logs

### Phase 3 — Milestone 3: Unified Flutter App — Seller Mode (`03` §7.1)
- [ ] Shared Auth (Email/Password, session persistence) & role-gated Seller Mode
- [ ] Onboarding/verification upload, opening hours, service areas, & fees
- [ ] Hybrid catalogue (global import + custom items) & dual stock management
- [ ] Live order queue, 15m Accept/Reject, Preparing, Dispatch/Ready, & single-screen Handover + COD check

### Phase 4 — Milestone 4: Unified Flutter App — Customer Mode & E2E (`03` §7.1)
- [ ] Guest discovery (Faisalabad areas/GPS), open-first nearest-first shop list, & price comparison
- [ ] 1-seller cart, checkout login merge, immediate COD checkout, & live order tracking
- [ ] Pre-prep cancel, 2h complaint/COD discrepancy + evidence upload, & verified reviews
- [ ] In-app Customer/Seller mode switcher, EN/UR strings, & full E2E tests

---

## Tests Status

| Test / Suite | Category | Status | Notes |
|---|---|---|---|
| `05` §4 #24 — 6-part `sabziwala_api_role` DB integration suite | DB / Security | **run - passed** | `tests/db/test_stock_trigger.py` — 6/6 passed on Supabase as `sabziwala_api_role` |
| Backend API & concurrency tests (`tests/api/`) | Backend | **run - passed** | `tests/api/` — 122/122 passed (`test_jwt_verification.py`, `test_auth_and_rbac.py`, `test_errors_and_rate_limit.py`, `test_geography_and_discovery.py`, `test_account_and_deletion.py`, `test_persistence.py`, `test_seller_setup.py`, `test_seller_listings.py`, `test_cart.py`, `test_checkout.py`, `test_order_lifecycle_m5a.py`, `test_order_lifecycle_m5b.py`, `test_order_lifecycle_m6.py`, `test_disputes_reviews_notifications.py`, `test_admin_m10.py`, `test_demo_hardening_m11.py`) |
| Background Worker tests (`tests/worker/`) | Backend Worker | **run - passed** | `tests/worker/test_worker_timers_m7.py` (15/15) + `tests/worker/test_worker_m8.py` (12/12) — 27/27 passed (`sabziwala_api_role`, `READ COMMITTED`, zero real sleeps, `-n 4`-safe) |
| Admin Web Dashboard tests (`admin/`) | Admin Web | **run - passed** | `admin/src/test/` — 63/63 passed across 8 files (`api.test.ts` 4, `adminApi.test.ts` 8, `validation.test.ts` 13, `authGating.test.tsx` 14, `authSessionLogin.test.tsx` 5, `sellerVerification.test.tsx` 9, `globalLibrary.test.tsx` 5, `moderation.test.tsx` 5); `tsc --noEmit && vite build` green |
| Flutter Customer/Seller app tests (`mobile/`) | Mobile | **not run** | Not written yet |

*(Categories: `written` | `run - passed` | `run - failed` | `not run`)*

---

## Known deviations

- **`backend/migrations/005_stock_movements_trigger.sql` (`ALTER DEFAULT PRIVILEGES FOR ROLE sabziwala_stock_lock_owner`):** Wrapped the four `ALTER DEFAULT PRIVILEGES FOR ROLE sabziwala_stock_lock_owner ...` statements in a `DO $$ ... EXCEPTION WHEN SQLSTATE '42501'` handler that emits a `NOTICE` and skips them on managed Postgres (Supabase), because the `postgres` role on Supabase is not a true superuser and raises `42501 permission denied to change default privileges`. `docs/05_DATABASE_ERD.md` was not edited.
- **Role membership & function ACL order in `005_stock_movements_trigger.sql` and `test_5_public_role_exposure` (Supabase / PG16+):** On PG16+, role creators (`postgres` on Supabase) hold `ADMIN` without `SET`, so `005_stock_movements_trigger.sql` temporarily grants `WITH INHERIT FALSE, SET TRUE` before `ALTER FUNCTION ... OWNER TO sabziwala_stock_lock_owner` and revokes that temporary grant immediately after; `REVOKE ALL` / `GRANT EXECUTE` on `fn_validate_stock_movement_reversal()` also runs *before* ownership transfer so `PUBLIC` does not retain `EXECUTE`. In `tests/db/test_stock_trigger.py`, `test_5_public_role_exposure` checks lowercase `"public"` as required by PostgreSQL privilege functions. `docs/05_DATABASE_ERD.md` §5 Item 3 was not edited yet.
- **Task 1B low-risk implementation notes:** `SUPABASE_SERVICE_ROLE_KEY` is optional in `backend/app/core/config.py` (when unset, `POST /api/v1/account/deletion-request` still commits `Tx 1` DB anonymization, logs `ANONYMIZATION_CLEANUP_FAILED`, and returns `cleanup_status: "PENDING_ASYNC_RETRY"`). `DELETE /api/v1/account/device-tokens/{token_id}` soft-deactivates tokens (`is_active = FALSE`) for auditability. Public discovery endpoints omit `contact_phone` and `owner_full_name` (`PTS-05`). `GET /api/v1/sellers/{seller_id}/voice-catalogue` (`Phase 2 Seam`) and `[FYP Stretch]` weighted ranking were skipped per cut-line.
- **Milestone M1 async driver switch (`backend/app/core/db.py`):** Normalized `DATABASE_URL` from `postgresql+asyncpg://` to pure-Python `postgresql+psycopg://` (dropping `prepared_statement_cache_size` and setting `connect_args={"prepare_threshold": None}` for Supavisor `:6543`, plus `asyncio.WindowsSelectorEventLoopPolicy()` on `win32`) because Windows Application Control blocked `asyncpg`'s compiled `protocol` extension. `.env` was not edited.
- **Milestone M2 demo seller approval (before Admin APIs in M10):** To approve a test seller for local demo/testing using one SQL statement in the Supabase SQL Editor (replace `<seller_uuid>` with the `seller_id` returned by `POST /api/v1/seller/onboarding`):
  ```sql
  UPDATE public.seller_profiles SET verification_status = 'VERIFIED_ACTIVE', updated_at = NOW() WHERE id = '<seller_uuid>';
  ```
- **Milestone M4 implementation notes (`06` §7 / `05` v1.7):** `SCHEDULED` orders (`FYP Stretch`) are rejected with `422 VALIDATION_ERROR` (`details.reason = "SCHEDULED_NOT_SUPPORTED"`), keeping slot fields in the schema and idempotency parity check; all domain `422` rejections use canonical `error.code = "VALIDATION_ERROR"` with `details.reason`; `seller_listings.custom_unit_label` populates `order_item_snapshots.snapshot_custom_unit` and `seller_profiles.contact_phone` is joined for customer views; PK phone numbers normalize to ASCII `+923XXXXXXXXX`; seller `?tab=` partitions all 16 states into `new` (`PLACED`), `preparing` (`ACCEPTED`, `AWAITING_CUSTOMER_ITEM_APPROVAL`, `MODIFICATION_REQUESTED`, `PREPARING`, `PREP_CANCEL_REQUESTED`, `ADMIN_ESCALATED`), `dispatch_ready` (`READY_FOR_PICKUP`, `OUT_FOR_DELIVERY`, `DISPATCH_INTERCEPT_REQUESTED`, `DELIVERED_PENDING_CONFIRM`), `completed` (`COMPLETED`), and `cancelled` (`REJECTED`, `EXPIRED_NO_RESPONSE`, `CANCELLED`, `FAILED_HANDOVER`). In M9, update `can_review` in `backend/app/services/orders/views.py` to also check `NOT EXISTS (reviews)`.
- **Milestone M5a implementation notes (`06` §8.1, §8.3):** `reject` writes `cancellation_actor = 'SELLER'`, `cancellation_reason_code = NULL`, `cancellation_note = reason`, `cancelled_at = ts` (matching `05` v1.7 schema, which has no `rejected_at`/`rejection_reason` columns or `SEL_REJECTED` code).
- **Milestone M5b implementation notes (`06` §8.1, §8.3):** Resolved M5a Auditor follow-ups (`\x00` NUL-byte rejection across M5a+M5b text schemas, `OUT_FOR_DELIVERY + MISSED_SLOT_REVISED_ETA` and `COMPLETED` cancel regression tests). `failed_handover_image_signed_url` is generated post-commit via FastAPI DI (`get_download_url_signer` in `backend/app/api/deps.py`) after `await session.commit()` so no DB row locks or transactions are held across external Storage HTTP calls; `evidence_image_path` is strictly scoped to `orders/{order_id}/` with segment allow-listing (`^[A-Za-z0-9._-]+$`). Reaches API **DEMO SLICE** (`browse → cart → checkout → accept → handover → COMPLETED`).
- **Milestone M6 implementation notes (`06` §8.2 / `05` v1.7):** Uses canonical DB/API names (`CANCEL_ENTIRE_ORDER`, `REMOVE_AND_DELIVER_REST`, `ASK_ME_FIRST`, `OP05_UNAVAILABLE_TIMEOUT`); `order_monitor_states` is untouched for OP-05. `ASK_ME_FIRST` locks all involved source + substitute target `seller_listings` in a single `ORDER BY id ASC FOR SHARE` query and inserts `order_change_proposal_items` sorted by `source_listing_id ASC` to preserve Rank 5 lock ordering. `respond_unavailable_proposal` enforces `expires_at <= now` (`409 INVALID_STATE_TRANSITION`), prioritizes `status = 'PENDING'` over prior proposals on timestamp ties, allows `SET_QTY` reduction in `ACCEPTED`/`PREPARING` even when `seller_is_available = FALSE`, and guards `NUMERIC(10,2)` bounds (`422 AMOUNT_OVERFLOW`).
- **Milestone M7 implementation notes (`06` §11.1 / `05` v1.7):** `OP03_PREP_CANCEL_ADMIN` logs `ADMIN_SLA_BREACH` in `order_status_history.note` + structured logger because `admin_audit_logs` enforces `admin_user_id NOT NULL` and `acted_by_role IN ('operational_admin', 'super_admin')`. Single-worker lockfile uses `fcntl.flock(..., LOCK_EX | LOCK_NB)` on POSIX (default `/tmp/sabziwala_worker.lock`) and `msvcrt.locking(..., LK_NBLCK, 1)` on Windows (default `<tempdir>/sabziwala_worker.lock`). Implemented `OP07_MISSED_SLOT_CHECK`, `D20_MODIFICATION_TIMEOUT`, and `OP04_DISPATCH_INTERCEPT` alongside the 5 mandatory MVP timers so due `OP07` rows scheduled by M5a/M6 never fail as unknown job types. Note for M8/hardening: M1 `anonymization.py` (`user_profiles FOR UPDATE` then `UPDATE orders`) vs `OP06_HANDOVER_AUTOCOMPLETE` (`orders FOR UPDATE` then `notifications` FK `FOR KEY SHARE`) can theoretically collide (`40P01`), which `Tx 2` safely retries.
- **Milestone M8 implementation notes (`06` §3.1 Step C, §11.2–11.3):** `FCM_PROJECT_ID` and `GOOGLE_APPLICATION_CREDENTIALS` are optional in `backend/app/core/config.py`; when unset, `FCMHttpV1Sender` returns `RETRYABLE` so outbox rows safely retry without deactivating device tokens. HTTP `404` without `UNREGISTERED` is classified as `RETRYABLE` (preventing project-ID misconfiguration from deactivating valid tokens). `run_monitor_sweep_cycle`, `run_outbox_poll_cycle`, and `run_reconciliation_cycle` accept optional test-scoping ID filters (`order_ids`, `admin_user_ids`, `target_user_ids`, `user_ids`) that default to `None` in production for `-n 4` test isolation. `BUILD_CHEATSHEET.md` updated with `--basetemp=E:\pytest_tmp` guidance for low `C:` disk space.
- **Milestone M9 implementation notes (`06` §9 & §9.1):** Dispute evidence paths are strictly scoped to `disputes/{user_id}/{uuid}.{ext}` or party-verified `orders/{order_id}/{user_id}/{uuid}.{ext}` with `is_safe_storage_path` segment checks; `POST /api/v1/orders/{order_id}/cod-discrepancy/customer-note` appends customer note text onto `cod_discrepancies.description` (matching `004_tables_cluster_d.sql`, which has no separate `customer_note` column); `CodDiscrepancyCreateRequest.claimed_cash_pkr` enforces `0.00 <= value <= 99999999.99`, `allow_inf_nan=False`, and at most 2 decimal places (`422 VALIDATION_ERROR`); `authorize_dispute_evidence_download` requires an active `seller` role in `user_roles` for seller-party access and executes Storage signing post-commit (`await session.commit()` before signing).
- **Milestone M10 implementation notes (`06` §10 & `04` §4.2):** Skipped the 3 `FYP Stretch` endpoints (`GET /api/v1/admin/orders/monitoring`, `GET /api/v1/admin/customers/op09-review-queue`, `POST /api/v1/admin/global-products/bulk-update`). `POST /api/v1/admin/global-product-suggestions/{id}/decision` (`APPROVE`) returns `422 VALIDATION_ERROR` if `suggested_unit_type = 'custom'` and no standard unit override is supplied (`global_products.default_unit_type` forbids `'custom'`). `POST /api/v1/admin/moderation/actions` blocks self-moderation, blocks `operational_admin` from moderating any admin or downgrading `PERMANENT_BAN`/`INDEFINITE_SUSPENSION`/`SUSPENDED` sellers, and restores `REINSTATED` sellers to `'VERIFIED_ACTIVE'` only when an `APPROVED` verification request exists (else `'PENDING_VERIFICATION'`). `RESOLVED_SELLER_HOLD` preserves `'SUSPENDED'` on anonymized/suspended sellers so `chk_seller_profiles_pii_active` is never violated. `SupabaseAuthAdminClient.disable_user` logs a warning and returns cleanly when `SUPABASE_SERVICE_ROLE_KEY` is unset (dev environments). `scripts/seed_super_admin.py` reads `SUPER_ADMIN_USER_ID` + `SUPER_ADMIN_EMAIL` (env or CLI args) and connects as `sabziwala_api_role` to idempotently upsert `user_profiles` + active `super_admin` `user_roles`.
- **Milestone M12 implementation notes (`admin/`):** Standalone Vite + React + TypeScript app in `admin/` (root Vite starter files and `admin/.gitkeep` untouched). Roles and account status are fetched exclusively from `GET /api/v1/auth/me` (never JWT `user_metadata`). Reviewer noted two minor non-blocking follow-ups for M13: deduplicate `session_login=true` when `signIn()` and `onAuthStateChange("SIGNED_IN")` both fire, and add an explicit `is_restricted: true` unit test case.
- **Milestone M13 implementation notes (`admin/`):** Implemented `SellerVerificationPage`, `GlobalLibraryPage`, `ModerationPage` (paste-ID UUID-validated forms since M10 has no listing/review list endpoints), `DocumentViewer` (5-min expiry timer + "Refresh links", `storage_path` omitted from UI), `adminApi.ts` (clamped `limit` `1..30`), and `validation.ts`. Resolved both M12 follow-ups (`loginLoggedTokenRef` deduplication in `AuthContext.tsx` and explicit `is_restricted: true` test in `authGating.test.tsx`). Set `testTimeout: 15000` in `admin/vitest.config.ts` to prevent jsdom `userEvent` timeouts on 36-char UUIDs under parallel runs.
