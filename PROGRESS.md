# Sabzi Wala — Project Progress

**Last done:** Completed Milestone M4 (Checkout and order views — HIGH risk) on branch `task-m4-checkout-orders` — **READY TO MERGE** (`Reviewer: PASS`, `Auditor: APPROVED_TO_MERGE`). Created `backend/app/schemas/orders.py`, `backend/app/services/order_events.py` (reusable transactional helper for `order_status_history`, bilingual EN/UR `notifications` + 4-col composite FK `notification_outbox`, and `scheduled_jobs`), `backend/app/services/orders/placement.py` (lock-first `READ COMMITTED` checkout in strict `user_profiles (1) -> seller_profiles (2) -> seller_listings ORDER BY id ASC (5)` order, `Idempotency-Key` replay/conflict, 3-`PLACED` cap, zero `stock_qty`/`stock_movements` writes, `OP01_SELLER_RESPONSE` timer, cart clear), `backend/app/services/orders/views.py` (customer/seller list & detail views + `06` §2.5 phone masking), `backend/app/api/v1/orders.py`, `backend/app/api/v1/seller_orders.py`, registered both in `backend/app/api/v1/router.py`, and added `tests/api/test_checkout.py` (including real-DB concurrency tests for duplicate `Idempotency-Key`, 3-`PLACED` cap race, customer deletion vs checkout, and seller deletion vs checkout). Verified with `cd backend; python -c "import app.main"`, `tests/api/test_checkout.py` (`12/12 passed`), and full `tests/api` (`61/61 passed`).
**Next:** Merge `task-m4-checkout-orders` into `main` and start Milestone M5a (Accept/reject/prepare/dispatch + free cancel).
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
- [ ] Implement atomic Checkout (`Idempotency-Key`, 3-order cap), 16-state Order Engine, COD Handover, & Disputes
- [ ] Implement Background Worker (timer poller, notification outbox/FCM, 60s monitor sweep) & Admin APIs

### Phase 2 — Milestone 2: React Admin Web Dashboard (`03` §7.1)
- [ ] Admin login (`operational_admin` & `super_admin` role gating)
- [ ] Seller verification queue & document viewer (5-min signed URLs)
- [ ] Global library suggestions/approvals & listing/review moderation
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
| `05` §4 #24 — 6-part `sabziwala_api_role` DB integration suite | DB / Security | **run - passed** | `tests/db/test_stock_trigger.py` — 6/6 passed (`40 passed` combined run in `249.47s`) on Supabase as `sabziwala_api_role` |
| Backend API & concurrency tests (`tests/`) | Backend | **run - passed** | `tests/api/` — 61/61 passed (`test_jwt_verification.py`, `test_auth_and_rbac.py`, `test_errors_and_rate_limit.py`, `test_geography_and_discovery.py`, `test_account_and_deletion.py`, `test_persistence.py`, `test_seller_setup.py`, `test_seller_listings.py`, `test_cart.py`, `test_checkout.py`) |
| Admin Web Dashboard tests (`admin/`) | Admin Web | **not run** | Not written yet |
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
