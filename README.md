# Sabzi Wala — Backend API & Worker

Hyperlocal Cash-on-Delivery (COD) marketplace backend for fresh produce in Faisalabad, Pakistan (FastAPI + PostgreSQL/Supabase + Async Worker).

## Prerequisites

- **Python 3.11** (Windows or Linux/macOS)
- A Supabase PostgreSQL project with `.env` configured (see `.env.example`)
- Runtime database role `sabziwala_api_role` (provisioned by `backend/migrate.py`)

## 1. Environment Setup

Create `.env` from `.env.example` and fill in your Supabase URL, keys, `DATABASE_URL` (`sabziwala_api_role`), and `MIGRATION_DATABASE_URL` (owner connection, used only for migrations and test teardown).

**Windows PowerShell:**
```powershell
Copy-Item .env.example .env
python -m pip install -r backend/requirements.txt
```

**macOS / Linux (POSIX):**
```bash
cp .env.example .env
python3 -m pip install -r backend/requirements.txt
```

## 2. Database Migrations

Apply migrations `001`–`007` (uses `MIGRATION_DATABASE_URL` only):

```powershell
python backend/migrate.py
```

## 3. Run the API Server

**Windows PowerShell:**
```powershell
cd backend; python -m uvicorn app.main:app --reload
```

**macOS / Linux (POSIX):**
```bash
cd backend && python3 -m uvicorn app.main:app --reload
```

Health checks:
- `GET http://127.0.0.1:8000/health`
- `GET http://127.0.0.1:8000/health/db` (verifies `db_role == "sabziwala_api_role"`)

## 4. Run the Background Worker

Runs scheduled order timers (`scheduled_jobs`), notification outbox dispatch (`notification_outbox` -> FCM), SLA monitors, and anonymization reconciliation:

**Windows PowerShell:**
```powershell
cd backend; python -m app.worker
```

**macOS / Linux (POSIX):**
```bash
cd backend && python3 -m app.worker
```

## 5. Operational CLI Commands

### Seed initial `super_admin` (idempotent)
```powershell
python scripts/seed_super_admin.py --user-id <SUPABASE_AUTH_UUID> --email admin@sabziwala.pk
```
*(Alternatively set `SUPER_ADMIN_USER_ID` and `SUPER_ADMIN_EMAIL` in the environment.)*

### Reconcile pending account anonymizations
**Windows PowerShell:**
```powershell
cd backend; python -m app.ops.reconcile_anonymization --all
```

**macOS / Linux (POSIX):**
```bash
cd backend && python3 -m app.ops.reconcile_anonymization --all
```

## 6. Run the End-to-End Backend Demo

Executes the full 3-stage marketplace lifecycle (Guest Discovery -> Seller Onboarding & Admin Approval -> Customer Checkout, COD Handover & Verified Review).

By default, it runs directly against the ASGI app inside a rolled-back database transaction so **zero rows persist** in Supabase:

```powershell
python scripts/run_backend_demo.py
```

Optional live-server mode:
```powershell
python scripts/run_backend_demo.py --base-url http://127.0.0.1:8000 --seller-token <JWT> --admin-token <JWT> --customer-token <JWT>
```

## 7. Run the Test Suite (Parallel `pytest -n 4`)

**Windows PowerShell:**
```powershell
python -m pytest -n 4 --basetemp=E:\pytest_tmp tests/api tests/db tests/worker
if (Test-Path E:\pytest_tmp) { Remove-Item -Recurse -Force E:\pytest_tmp }
```

**macOS / Linux (POSIX):**
```bash
python3 -m pytest -n 4 --basetemp=/tmp/pytest_tmp tests/api tests/db tests/worker
rm -rf /tmp/pytest_tmp
```

Smoke-check app import:
```powershell
cd backend; python -c "import app.main"
```
