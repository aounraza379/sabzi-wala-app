# Sabzi Wala — Project Progress

**Last done:** Implemented Milestone M1 on branch `task-m1-single-transaction` (branched from `task-1b-geo-discovery-account`): `get_db` now provides one transaction per request (`async with session.begin():`), removed all `begin()`/`begin_nested()`/`in_transaction()` branching from `api/v1/auth.py`, `api/v1/account.py`, and `services/anonymization.py`, committed account deletion Tx 1 before external Auth/Storage cleanup runs, ensured empty `PATCH /account/addresses/{id}` returns `422 VALIDATION_ERROR`, and added real-`get_db` persistence test `tests/api/test_persistence.py`.
**Next:** Unblock `asyncpg` DLL loading on this Windows machine (or approve switching async driver to pure-Python `psycopg`), re-run `tests/api` to verify all 34 tests pass, get HIGH-risk review on M1, and then merge `task-1b-geo-discovery-account` + `task-m1-single-transaction`.
**Blockers:** Windows Application Control is blocking `asyncpg`'s compiled extension (`asyncpg/protocol/protocol.cp311-win_amd64.pyd`), causing 16 DB-backed tests in `tests/api/` to fail/error at engine creation (`ImportError: DLL load failed while importing protocol: An Application Control policy has blocked this file`). `tests/db/test_stock_trigger.py` (which uses pure-Python `psycopg`) passed `6/6`.

---

## Phases & Checklists

### Phase 0 — Spec Alignment & Project Setup
- [x] Task 0: Apply 7 doc alignment edits & bump `05` → `v1.7`, `06` → `v1.5`
- [x] Task 1: Create `backend/`, `mobile/`, `admin/`, `tests/`, `PROGRESS.md`, `BUILD_CHEATSHEET.md`, `.gitignore`, `.env.example`

### Phase 1 — Milestone 1: Database & FastAPI Backend (`03` §7.1)
- [x] Run PostgreSQL migrations (`05` v1.7 — 37 tables, RLS, `sabziwala_api_role`, `SECURITY DEFINER` trigger)
- [x] Run 6-part `sabziwala_api_role` integration test suite
- [x] Bootstrap FastAPI app, Auth/JWT/RBAC, Haversine discovery, & rate limiting *(Task 1A + Task 1B complete)*
- [ ] Implement Seller onboarding, catalogue, dual stock, & Cart endpoints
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
| `05` §4 #24 — 6-part `sabziwala_api_role` DB integration suite | DB / Security | **run - passed** | `tests/db/test_stock_trigger.py` — 6/6 passed (`43.08s`) on Supabase as `sabziwala_api_role` |
| Backend API & concurrency tests (`tests/`) | Backend | **run - failed** | `tests/api/` — `18 passed, 2 failed, 14 errors` (`10.74s`): all 16 DB-backed tests blocked by Windows Application Control on `asyncpg/protocol` DLL; all 18 non-DB tests passed |
| Admin Web Dashboard tests (`admin/`) | Admin Web | **not run** | Not written yet |
| Flutter Customer/Seller app tests (`mobile/`) | Mobile | **not run** | Not written yet |

*(Categories: `written` | `run - passed` | `run - failed` | `not run`)*

---

## Known deviations

- **`backend/migrations/005_stock_movements_trigger.sql` (`ALTER DEFAULT PRIVILEGES FOR ROLE sabziwala_stock_lock_owner`):** Wrapped the four `ALTER DEFAULT PRIVILEGES FOR ROLE sabziwala_stock_lock_owner ...` statements in a `DO $$ ... EXCEPTION WHEN SQLSTATE '42501'` handler that emits a `NOTICE` and skips them on managed Postgres (Supabase), because the `postgres` role on Supabase is not a true superuser and raises `42501 permission denied to change default privileges`. `docs/05_DATABASE_ERD.md` was not edited.
- **Role membership & function ACL order in `005_stock_movements_trigger.sql` and `test_5_public_role_exposure` (Supabase / PG16+):** On PG16+, role creators (`postgres` on Supabase) hold `ADMIN` without `SET`, so `005_stock_movements_trigger.sql` temporarily grants `WITH INHERIT FALSE, SET TRUE` before `ALTER FUNCTION ... OWNER TO sabziwala_stock_lock_owner` and revokes that temporary grant immediately after; `REVOKE ALL` / `GRANT EXECUTE` on `fn_validate_stock_movement_reversal()` also runs *before* ownership transfer so `PUBLIC` does not retain `EXECUTE`. In `tests/db/test_stock_trigger.py`, `test_5_public_role_exposure` checks lowercase `"public"` as required by PostgreSQL privilege functions. `docs/05_DATABASE_ERD.md` §5 Item 3 was not edited yet.
- **Task 1B low-risk implementation notes:** `SUPABASE_SERVICE_ROLE_KEY` is optional in `backend/app/core/config.py` (when unset, `POST /api/v1/account/deletion-request` still commits `Tx 1` DB anonymization, logs `ANONYMIZATION_CLEANUP_FAILED`, and returns `cleanup_status: "PENDING_ASYNC_RETRY"`). `DELETE /api/v1/account/device-tokens/{token_id}` soft-deactivates tokens (`is_active = FALSE`) for auditability. Public discovery endpoints omit `contact_phone` and `owner_full_name` (`PTS-05`). `GET /api/v1/sellers/{seller_id}/voice-catalogue` (`Phase 2 Seam`) and `[FYP Stretch]` weighted ranking were skipped per cut-line.
