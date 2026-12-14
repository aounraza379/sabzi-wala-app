# PROJECT_STATE — Sabzi Wala (stable reference)
Live checklist = `PROGRESS.md`. This file holds facts that rarely change. Updated: 2026-12-15 (Task 1B built, not merged).
Source of truth = `docs/` (00, 02, 03, 04 v2.9, 05 v1.7, 06 v1.5). Never edit `docs/` without asking the user. Repo copies win over any other copy.

## 1. Product (locked)
Faisalabad-first local commerce. One Flutter app (Guest / Customer / Seller modes), FastAPI backend, Supabase (Auth, Postgres, Storage), separate React admin. COD only, 0% commission, seller-managed pickup/delivery, one seller per cart/order, English + Urdu. Out of scope: online payments, riders, voice AI, every `FYP Stretch` endpoint.

## 2. Status snapshot
- **Done and merged:** Phase 0; migrations 001–007 applied on Supabase; 6/6 DB trigger tests (`tests/db`); Task 1A + 1A.1 (FastAPI foundation, ES256 JWKS auth, DB-backed RBAC, error envelope, slowapi, `/health`, `/health/db`, `GET /auth/me`, hardening).
- **Built, NOT merged:** Task 1B on branch `task-1b-geo-discovery-account` — cities, areas, `locations/snap`, discovery (shops, shop detail, listings, search, compare, reviews), account (profile, device tokens, security events, password-changed, addresses CRUD, `deletion-request` + anonymization service). 33 API tests pass (rolled-back transactions). **Merge blocked by Known issue 1.**
- **Not started:** everything else (see `ROADMAP.md`).
- **Deliberately skipped:** voice-catalogue (Phase 2 seam), RankScore ranking (Stretch).

## 3. Stack (pinned in `backend/requirements.txt`)
Python 3.11 on the user's Windows machine. FastAPI 0.167.0, uvicorn 0.56.0, SQLAlchemy 2.0.40 (async, raw SQL via `text()`), asyncpg 0.32.0, PyJWT 2.15.1, httpx 0.29.0, slowapi 0.1.10, pydantic-settings 2.16.4, pytest 9.2.0, pytest-asyncio 1.5.0 (`asyncio_mode=auto`), psycopg 3.3.10 (migrations + `tests/db`).
Supabase: Auth (ES256 JWKS), Postgres via Supavisor `:6543` (runtime, `statement_cache_size=0`) and `:5432` direct (migrations only). Planned: React in `admin/`, Flutter in `mobile/`, FCM.

## 4. Folder structure
```
backend/app/main.py                 app factory, middleware, handlers, /health, /health/db
backend/app/core/                   config, db, errors (AppError), security (JWKS/JWT), rate_limit, request_context
backend/app/api/deps.py             get_verified_jwt, get_current_user, require_roles/seller/admin/super_admin, assert_owner
backend/app/api/v1/                 router.py, auth.py, geography.py, discovery.py, account.py
backend/app/schemas/                auth, common (pagination), geography, account
backend/app/services/               geo.py (Haversine), anonymization.py
backend/migrations/001..007_*.sql   APPLIED — never edit
backend/migrate.py                  migration runner (schema_migrations table)
tests/api/                          API tests (conftest: local ES256 keys, mock JWKS, db_rollback_session)
tests/db/test_stock_trigger.py      6-part DB security suite (as sabziwala_api_role)
docs/                               specs (read-only); docs/_archive = history
admin/, mobile/                     empty (.gitkeep)
root: AGENTS.md, ROADMAP.md, TASK_TEMPLATE.md, PROGRESS.md, BUILD_CHEATSHEET.md, pytest.ini, .env(.example)
LEFTOVER (not ours): index.html, package.json, vite.config.ts, tsconfig.json, metadata.json, src/, public/ (AI Studio Vite starter). Do not build on them; ask the user before deleting.
```

## 5. Database essentials
- 37 tables (`BUILD_CHEATSHEET.md` §1). `orders` has 16 order / 7 payment / 7 delivery states guarded by `chk_orders_state_matrix`.
- Runtime role `sabziwala_api_role` (LOGIN, NOINHERIT, NOBYPASSRLS). Append-only (SELECT/INSERT only): `stock_movements`, `order_status_history`, `user_security_events`, `global_product_versions`, `admin_audit_logs`. Column-restricted UPDATE: `order_item_snapshots`, `notifications`, `moderation_actions`. Most tables have no DELETE (soft delete). Exact grants: `006_rls_grants_policies.sql`.
- `fn_validate_stock_movement_reversal` is SECURITY DEFINER, owned by `sabziwala_stock_lock_owner`.
- Lock order (always ascending): `user_profiles`(1) → `seller_profiles`(2) → `orders`(3) → `scheduled_jobs`(4) → `seller_listings` ORDER BY id (5) → `stock_movements` (6, via trigger). Isolation: READ COMMITTED.
- Stock: checkout only validates; reservation happens at seller accept (`RESERVE` rows, `stock_qty` decrement); restoration is strictly 1-to-1 (`RESTORE`/`RESTORE_ADJUST`).
- Use the real columns: `seller_listings.unit_type`, `custom_unit_label`, `normalized_base_unit`, `normalized_unit_price_pkr`. `06` §7.1 mentions `unit_value`/`normalized_unit` — they do not exist (see `schema_drift_report.md`).
- Seeded: Faisalabad city + areas (e.g. "D-Ground"), `platform_settings`, "Vegetables" category, 15 global products.

## 6. API conventions already built
- Errors: `AppError(status, code, message, details)` → `{"error": {code, message, details, request_id}}`; codes only from `06` §2.2.
- Auth: Supabase JWT (ES256/RS256 only) → roles/status read from DB each request → order: anonymized → banned → restricted. Never trust `user_metadata`.
- Rate limits (constants in `core/rate_limit.py`): guest discovery 60/min IP; auth/account 20/min; orders 10/min per customer; upload URLs 20/min per user.
- Pagination: shops ≤ 20, others ≤ 30; envelope `{items,total,limit,offset,has_more}`.

## 7. Known issues / technical debt
1. **Transaction/commit pattern (verify before merging 1B):** routes use `session.begin_nested() if session.in_transaction() else session.begin()`. After `get_current_user` has queried, the session is already in a transaction, so writes may only reach a SAVEPOINT and never commit. Tests cannot catch this (they use a rolled-back session). Fixed by Milestone M1.
2. `PATCH /account/addresses/{id}` with an empty body builds invalid SQL (500). Concurrent default-address switches can hit the partial unique index (500).
3. `docs/05` §5 Item 3 SQL differs from tested migration 005 (SET TRUE membership, ACL before ownership transfer). Docs not yet aligned (needs user approval).
4. Tests hit remote Supabase: ~3.5 min per 10–30 tests. Consider a local Postgres later.
5. Windows App Control blocked SQLAlchemy's compiled extension; installed pure-Python (`--no-binary sqlalchemy`). Keep this as a local note, not a requirement for other machines.
6. `SUPABASE_SERVICE_ROLE_KEY` is optional in config; needed for deletion cleanup, signed URLs, admin user management. Anonymization cleanup reconciliation worker (06 §3.1 step C) not built (Milestone M8).
7. Real test user `test@gmail.com` exists on the dev project — delete before launch.
8. Deletion-vs-checkout concurrency test is deferred until checkout exists (M4).
9. `PROGRESS.md` "Next" text can go stale — update it every task.

## 8. Environment
`.env` (git-ignored): `DATABASE_URL` (api role, :6543, asyncpg), `MIGRATION_DATABASE_URL` (postgres, :5432), `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_JWKS_URL`, `SUPABASE_SERVICE_ROLE_KEY` (optional), `API_ROLE_PASSWORD`, `ADMIN_WEB_URL`, `APP_ENV`, `TRUST_PROXY_HEADERS`. Run API: `cd backend; python -m uvicorn app.main:app --reload`. Run tests from repo root: `python -m pytest -v tests/api tests/db`.
