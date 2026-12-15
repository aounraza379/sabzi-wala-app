---
trigger: always_on
---
# Sabzi Wala — coding rules (always on)
Workflow rules (branching, review gates, PROGRESS.md) are in `AGENTS.md` (rules 1–15). This file holds code standards.

## Architecture boundaries
- Routes (`api/v1/*.py`) stay thin: validate input, call a service or run SQL, return a schema. Business logic goes in `app/services/`.
- Raw SQL through `sqlalchemy.text()` with named parameters only. Never put user input into an f-string. An f-string is allowed only for fixed column names chosen by our code (e.g. a whitelisted SET clause).
- The app connects to the database ONLY as `sabziwala_api_role`. Never use the Supabase service-role key for database access; it is for Auth admin and Storage only.
- Roles and account status come from PostgreSQL, never from JWT metadata. Every endpoint checks role AND ownership (`assert_owner`).
- Errors: raise `AppError` with a code from `docs/06` §2.2. Do not invent codes.
- Money: `Decimal` with `ROUND_HALF_UP`, never float. Quantities: 3 decimals. Timestamps: UTC; shop hours in `Asia/Karachi`.
- Transactions: READ COMMITTED, one transaction per request, lock order `user_profiles → seller_profiles → orders → scheduled_jobs → seller_listings (ORDER BY id) → stock_movements`. Never branch on `session.in_transaction()` inside a route.
- Stock only changes at seller accept and at restore. Every restore is exactly 1-to-1 with its reservation row.
- Every state change in one transaction writes `order_status_history` + `notifications` + `notification_outbox` (+ `scheduled_jobs` when a timer applies).
- Rate-limit constants live in `core/rate_limit.py`; use them, do not hard-code strings.

## Naming and layout
- Python: `snake_case` files, functions, columns. One router per area in `api/v1/<area>.py`; schemas in `schemas/<area>.py`; tests in `tests/api/test_<area>.py`.
- Endpoint paths and field names must match `docs/06` exactly.

## Do NOT touch
- `docs/**` (ask first), `backend/migrations/001–007` (already applied; schema changes = a NEW numbered migration, and ask first), `.env`, any file with keys.
- `tests/db/test_stock_trigger.py` (you may add tests, never weaken existing ones).
- The JWT algorithm allow-list (`ES256`, `RS256` only) in `core/security.py`.
- The root Vite starter files (`index.html`, `package.json`, `src/`, `vite.config.ts`, `tsconfig.json`, `metadata.json`, `public/`) — not part of this product; ask before deleting.
- `.gitkeep` files.

## Mistakes that already cost us time (do not repeat)
1. Branching on transaction state to make tests pass (hides commit bugs).
2. Tests that sleep in real time; always mock the clock/sleep.
3. Privilege functions need role name `public` in lowercase, not `PUBLIC`.
4. Function ACL (`REVOKE`/`GRANT EXECUTE`) must be set before `ALTER FUNCTION ... OWNER TO`.
5. `git add -A` can stage secrets. Add files by name; never commit `.env` or files containing keys.
6. Windows blocks compiled SQLAlchemy extensions; do not change the SQLAlchemy install method without asking.
7. PowerShell: use `;` not `&&`; set env vars with `$env:NAME = "value"`.
8. Tests passing in a rolled-back session do not prove data was committed.

## Definition of done (run all; show real output)
1. During Builder/Reviewer/Auditor fix loops: run ONLY the current milestone's test file (`python -m pytest -n 4 tests/api/test_<milestone>.py`) + `cd backend; python -c "import app.main"`. At the final gate (once, after Reviewer + Auditor pass): run `python -m pytest -n 4 tests/api tests/db`.
2. `cd backend; python -c "import app.main"` succeeds.
3. For any new write endpoint: at least one test that proves ownership denial (403) and one failure path. All new tests must be `-n 4`-safe (fresh `uuid.uuid4()` per test, no shared hardcoded IDs/emails/slugs).
4. `git diff` shows no secrets, no unrelated files, no real-time sleeps in tests.
5. `PROGRESS.md` updated (Last done / Next / Blockers / deviations).
6. Commit on the task branch with files added by name; show the push command and one verify command.
7. Self-validation gate (no external manual review):
   - Keep `Architect` plans under 60 lines (file-by-file checklist only).
   - Normal milestones: Architect -> Builder -> Reviewer -> Final `pytest -n 4` pass -> Mark `READY TO MERGE`.
   - HIGH-risk milestones: Architect -> Builder -> Reviewer -> Auditor -> Final `pytest -n 4` pass -> Only when BOTH Reviewer (`PASS`) and Auditor (`APPROVED_TO_MERGE`) succeed, mark `READY TO MERGE`.
