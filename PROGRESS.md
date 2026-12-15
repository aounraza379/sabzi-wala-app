# Sabzi Wala — Project Progress

**Last done:** Completed Milestone M6 (Unavailable Items — OP-05 — HIGH risk) on branch `task-m6-unavailable-items` — **READY TO MERGE** (`Reviewer: PASS`, `Auditor: APPROVED_TO_MERGE`). Implemented `POST /api/v1/seller/orders/{order_id}/unavailable-items` (all 3 `unavailable_pref` branches: `CANCEL_ENTIRE_ORDER`, `REMOVE_AND_DELIVER_REST`, `ASK_ME_FIRST` from `PLACED`/`ACCEPTED`/`PREPARING`) and `POST /api/v1/orders/{order_id}/unavailable-proposal/respond` (`APPROVE`/`REJECT`, 10-minute `expires_at <= now` guard, idempotent replay, late-approval stock shortage fallback to `CANCELLED` `SEL_OUT_OF_STOCK` with 0 movements from `PLACED` or full 1-to-1 restore from `ACCEPTED`/`PREPARING`, and exact `Decimal` `ROUND_HALF_UP` subtotal/commission/COD recalculation with `AMOUNT_OVERFLOW` guards) in `backend/app/services/orders/unavailable.py`, `backend/app/services/orders/stock.py`, `backend/app/services/orders/views.py`, `backend/app/schemas/orders.py`, `backend/app/api/v1/seller_orders.py`, and `backend/app/api/v1/orders.py`. Added `tests/api/test_order_lifecycle_m6.py` (`13/13 passed`, including multi-round OP-05 1-to-1 `RESERVE_ADJUST`/`RESTORE_ADJUST` ledger invariants and real-DB concurrency tests). Verified with `cd backend; python -c "import app.main"` and full parallel `python -m pytest -n 4 tests/api tests/db` (`106/106 passed`: `100/100` `tests/api` + `6/6` `tests/db`).
**Next:** Merge `task-m6-unavailable-items` into `main` and start Milestone M7 (Worker part 1: timers — HIGH risk).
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
| `05` §4 #24 — 6-part `sabziwala_api_role` DB integration suite | DB / Security | **run - passed** | `tests/db/test_stock_trigger.py` — 6/6 passed on Supabase as `sabziwala_api_role` |
| Backend API & concurrency tests (`tests/`) | Backend | **run - passed** | `tests/api/` — 100/100 passed (`test_jwt_verification.py`, `test_auth_and_rbac.py`, `test_errors_and_rate_limit.py`, `test_geography_and_discovery.py`, `test_account_and_deletion.py`, `test_persistence.py`, `test_seller_setup.py`, `test_seller_listings.py`, `test_cart.py`, `test_checkout.py`, `test_order_lifecycle_m5a.py`, `test_order_lifecycle_m5b.py`, `test_order_lifecycle_m6.py`) |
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
- **Milestone M5a implementation notes (`06` §8.1, §8.3):** `reject` writes `cancellation_actor = 'SELLER'`, `cancellation_reason_code = NULL`, `cancellation_note = reason`, `cancelled_at = ts` (matching `05` v1.7 schema, which has no `rejected_at`/`rejection_reason` columns or `SEL_REJECTED` code).
- **Milestone M5b implementation notes (`06` §8.1, §8.3):** Resolved M5a Auditor follow-ups (`\x00` NUL-byte rejection across M5a+M5b text schemas, `OUT_FOR_DELIVERY + MISSED_SLOT_REVISED_ETA` and `COMPLETED` cancel regression tests). `failed_handover_image_signed_url` is generated post-commit via FastAPI DI (`get_download_url_signer` in `backend/app/api/deps.py`) after `await session.commit()` so no DB row locks or transactions are held across external Storage HTTP calls; `evidence_image_path` is strictly scoped to `orders/{order_id}/` with segment allow-listing (`^[A-Za-z0-9._-]+$`). Reaches API **DEMO SLICE** (`browse → cart → checkout → accept → handover → COMPLETED`).
- **Milestone M6 implementation notes (`06` §8.2 / `05` v1.7):** Uses canonical DB/API names (`CANCEL_ENTIRE_ORDER`, `REMOVE_AND_DELIVER_REST`, `ASK_ME_FIRST`, `OP05_UNAVAILABLE_TIMEOUT`); `order_monitor_states` is untouched for OP-05. `ASK_ME_FIRST` locks all involved source + substitute target `seller_listings` in a single `ORDER BY id ASC FOR SHARE` query and inserts `order_change_proposal_items` sorted by `source_listing_id ASC` to preserve Rank 5 lock ordering. `respond_unavailable_proposal` enforces `expires_at <= now` (`409 INVALID_STATE_TRANSITION`), prioritizes `status = 'PENDING'` over prior proposals on timestamp ties, allows `SET_QTY` reduction in `ACCEPTED`/`PREPARING` even when `seller_is_available = FALSE`, and guards `NUMERIC(10,2)` bounds (`422 AMOUNT_OVERFLOW`).
