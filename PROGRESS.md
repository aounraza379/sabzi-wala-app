# Sabzi Wala — Project Progress

**Last done:** Completed Task 1A — FastAPI foundation (`backend/app/`), Supabase ES256/RS256 JWKS auth, DB-backed RBAC & account status checks (`sabziwala_api_role`), canonical error envelope (`X-Request-ID`), `slowapi` rate limiting, `/health`, `/health/db`, and `GET /api/v1/auth/me`. Verified with `tests/api/` (`18 passed`) + `tests/db/test_stock_trigger.py` (`6 passed`) and live `uvicorn` smoke check.
**Next:** Task 1B: geography + guest discovery (`cities`, `areas`, `locations/snap`, `discovery/shops`, shop detail endpoints with Haversine and 60/min guest rate limit). *(Plus optional real Supabase token smoke check on `GET /api/v1/auth/me` and tiny docs alignment for `05` §5 Item 3.)*
**Blockers:** None.

---

## Phases & Checklists

### Phase 0 — Spec Alignment & Project Setup
- [x] Task 0: Apply 7 doc alignment edits & bump `05` → `v1.7`, `06` → `v1.5`
- [x] Task 1: Create `backend/`, `mobile/`, `admin/`, `tests/`, `PROGRESS.md`, `BUILD_CHEATSHEET.md`, `.gitignore`, `.env.example`

### Phase 1 — Milestone 1: Database & FastAPI Backend (`03` §7.1)
- [x] Run PostgreSQL migrations (`05` v1.7 — 37 tables, RLS, `sabziwala_api_role`, `SECURITY DEFINER` trigger)
- [x] Run 6-part `sabziwala_api_role` integration test suite
- [ ] Bootstrap FastAPI app, Auth/JWT/RBAC, Haversine discovery, & rate limiting *(Task 1A FastAPI/Auth/RBAC/rate-limiting done; Haversine discovery next in Task 1B)*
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
| `05` §4 #24 — 6-part `sabziwala_api_role` DB integration suite | DB / Security | **run - passed** | `tests/db/test_stock_trigger.py` — 6/6 passed (`50.36s`) on Supabase as `sabziwala_api_role` |
| Backend API & concurrency tests (`tests/`) | Backend | **run - passed** | `tests/api/` — 18/18 passed (`test_jwt_verification.py`, `test_auth_and_rbac.py`, `test_errors_and_rate_limit.py`); concurrency & feature tests to be added in upcoming tasks |
| Admin Web Dashboard tests (`admin/`) | Admin Web | **not run** | Not written yet |
| Flutter Customer/Seller app tests (`mobile/`) | Mobile | **not run** | Not written yet |

*(Categories: `written` | `run - passed` | `run - failed` | `not run`)*

---

## Known deviations

- **`backend/migrations/005_stock_movements_trigger.sql` (`ALTER DEFAULT PRIVILEGES FOR ROLE sabziwala_stock_lock_owner`):** Wrapped the four `ALTER DEFAULT PRIVILEGES FOR ROLE sabziwala_stock_lock_owner ...` statements in a `DO $$ ... EXCEPTION WHEN SQLSTATE '42501'` handler that emits a `NOTICE` and skips them on managed Postgres (Supabase), because the `postgres` role on Supabase is not a true superuser and raises `42501 permission denied to change default privileges`. `docs/05_DATABASE_ERD.md` was not edited.
- **Role membership & function ACL order in `005_stock_movements_trigger.sql` and `test_5_public_role_exposure` (Supabase / PG16+):** On PG16+, role creators (`postgres` on Supabase) hold `ADMIN` without `SET`, so `005_stock_movements_trigger.sql` temporarily grants `WITH INHERIT FALSE, SET TRUE` before `ALTER FUNCTION ... OWNER TO sabziwala_stock_lock_owner` and revokes that temporary grant immediately after; `REVOKE ALL` / `GRANT EXECUTE` on `fn_validate_stock_movement_reversal()` also runs *before* ownership transfer so `PUBLIC` does not retain `EXECUTE`. In `tests/db/test_stock_trigger.py`, `test_5_public_role_exposure` checks lowercase `"public"` as required by PostgreSQL privilege functions. `docs/05_DATABASE_ERD.md` §5 Item 3 was not edited yet.
