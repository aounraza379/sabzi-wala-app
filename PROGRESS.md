# Sabzi Wala — Project Progress

**Last done:** Updated `backend/migrations/005_stock_movements_trigger.sql` so pre-existing `CURRENT_USER` membership in `sabziwala_stock_lock_owner` logs a `NOTICE` and is left untouched instead of raising `P0001`, then re-ran `python backend/migrate.py` (resumed at `005`; `001`–`004` already applied).
**Next:** Resolve `SQLSTATE=42501: must be able to SET ROLE "sabziwala_stock_lock_owner"` on `ALTER FUNCTION public.fn_validate_stock_movement_reversal() OWNER TO sabziwala_stock_lock_owner` in `005_stock_movements_trigger.sql` on Supabase, then re-run `python backend/migrate.py` and `python -m pytest -v tests/db/test_stock_trigger.py`.
**Blockers:** `005_stock_movements_trigger.sql` failed with `SQLSTATE=42501: must be able to SET ROLE "sabziwala_stock_lock_owner"` during `ALTER FUNCTION public.fn_validate_stock_movement_reversal() OWNER TO sabziwala_stock_lock_owner`; `005`–`007` and all 6 DB tests in `tests/db/test_stock_trigger.py` are blocked (`not run`).

---

## Phases & Checklists

### Phase 0 — Spec Alignment & Project Setup
- [x] Task 0: Apply 7 doc alignment edits & bump `05` → `v1.7`, `06` → `v1.5`
- [x] Task 1: Create `backend/`, `mobile/`, `admin/`, `tests/`, `PROGRESS.md`, `BUILD_CHEATSHEET.md`, `.gitignore`, `.env.example`

### Phase 1 — Milestone 1: Database & FastAPI Backend (`03` §7.1)
- [ ] Run PostgreSQL migrations (`05` v1.7 — 37 tables, RLS, `sabziwala_api_role`, `SECURITY DEFINER` trigger)
- [ ] Run 6-part `sabziwala_api_role` integration test suite
- [ ] Bootstrap FastAPI app, Auth/JWT/RBAC, Haversine discovery, & rate limiting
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
| `05` §4 #24 — 6-part `sabziwala_api_role` DB integration suite | DB / Security | **not run** | `written` in `tests/db/test_stock_trigger.py` (6/6 tests); blocked because `005_stock_movements_trigger.sql` failed on Supabase (`42501: must be able to SET ROLE "sabziwala_stock_lock_owner"`) |
| Backend API & concurrency tests (`tests/`) | Backend | **not run** | Not written yet |
| Admin Web Dashboard tests (`admin/`) | Admin Web | **not run** | Not written yet |
| Flutter Customer/Seller app tests (`mobile/`) | Mobile | **not run** | Not written yet |

*(Categories: `written` | `run - passed` | `run - failed` | `not run`)*

---

## Known deviations

- **`backend/migrations/005_stock_movements_trigger.sql` (`ALTER DEFAULT PRIVILEGES FOR ROLE sabziwala_stock_lock_owner`):** Wrapped the four `ALTER DEFAULT PRIVILEGES FOR ROLE sabziwala_stock_lock_owner ...` statements in a `DO $$ ... EXCEPTION WHEN SQLSTATE '42501'` handler that emits a `NOTICE` and skips them on managed Postgres (Supabase), because the `postgres` role on Supabase is not a true superuser and raises `42501 permission denied to change default privileges`. `docs/05_DATABASE_ERD.md` was not edited.
- **Pre-existing role membership handling in `005_stock_movements_trigger.sql` (Supabase):** Replaced the `P0001` abort when `CURRENT_USER` (`postgres`) already holds membership in `sabziwala_stock_lock_owner` with a `NOTICE` that leaves the pre-existing membership untouched (neither granted nor revoked), while keeping the function ownership transfer, temporary `CREATE` on `public` + `REVOKE CREATE`, and `EXECUTE` grants. Re-running `migrate.py` then stopped at `SQLSTATE=42501: must be able to SET ROLE "sabziwala_stock_lock_owner"` on `ALTER FUNCTION public.fn_validate_stock_movement_reversal() OWNER TO sabziwala_stock_lock_owner`. `docs/05_DATABASE_ERD.md` was not edited.
