# Sabzi Wala — Full-Stack Marketplace

Hyperlocal Cash-on-Delivery (COD) marketplace for fresh produce in Faisalabad, Pakistan.

---

## Live Production Deployment (Free Tier)

| Component | Live URL / Platform | Status |
|---|---|---|
| **Backend API + Worker** | https://aounraza379-sabzi-wala-api.hf.space *(Hugging Face Spaces — Gradio + ZeroGPU)* | Live (`/health/db` → `sabziwala_api_role`) |
| **Admin Web Dashboard** | https://sabzi-wala-admin.vercel.app *(Vercel Hobby, `rootDirectory: admin`)* | Live (`CORS` connected to HF Space) |
| **Database / Auth / Storage** | Supabase PostgreSQL (`001`–`009`), RLS, Auth JWKS, Private + Public Buckets | Live |
| **Android Release APK** | GitHub Actions → **Build Android APK** with `api_base_url=https://aounraza379-sabzi-wala-api.hf.space` | On-demand release build |

> **Re-deploying backend updates to Hugging Face Spaces:**
> ```powershell
> .\scripts\push_backend_to_hf_space.ps1 -HfUsername aounraza379
> ```

---

## Quick Run Guide (Demo Day — Local)

Open **3 separate Windows PowerShell terminals** in the repository root (`e:\bigdata\git-clone\sabzi-wala-app`) and run one command per terminal:

### 1. Start Backend API (Terminal 1)
```powershell
.\.venv\Scripts\Activate.ps1; cd backend; python -m app.run_server
```

### 2. Start Admin Dashboard (Terminal 2)
```powershell
cd admin; npm run dev
```

### 3. Start Flutter Web App on Port 8080 (Terminal 3)
*(Automatically reads `SUPABASE_URL` and `SUPABASE_ANON_KEY` from your root `.env` file and points the app to `http://localhost:8000`.)*
```powershell
$envMap = @{}; Get-Content .env | ForEach-Object { if ($_ -match '^\s*([^#=\s]+)\s*=\s*(.+?)\s*$') { $envMap[$Matches[1]] = $Matches[2].Trim('"').Trim("'") } }; New-Item -ItemType Directory -Force -Path E:\flutter_tmp | Out-Null; $env:TEMP = "E:\flutter_tmp"; $env:TMP = "E:\flutter_tmp"; cd mobile; flutter run -d web-server --web-port 8080 --web-hostname localhost --dart-define=API_BASE_URL=http://localhost:8000 --dart-define="SUPABASE_URL=$($envMap['SUPABASE_URL'])" --dart-define="SUPABASE_ANON_KEY=$($envMap['SUPABASE_ANON_KEY'])"
```

### Localhost URLs to Open in Chrome *(never use `0.0.0.0`)*
- **Backend DB Health Check:** `http://localhost:8000/health/db` *(expects `{"status":"ok","db_role":"sabziwala_api_role"}`)*
- **Admin Web Dashboard:** `http://localhost:5173`
- **Flutter Web App (Customer / Seller):** `http://localhost:8080`

### Demo Login Credentials *(Password for all: `Demo@12345`)*
| Role | Email | Notes |
|---|---|---|
| **Customer** | `customer1@sabziwala.demo` | Also `customer2@sabziwala.demo` |
| **Seller (Verified)** | `seller1@sabziwala.demo` | Also `seller2@sabziwala.demo` |
| **Seller (Pending)** | `seller3@sabziwala.demo` | Pending admin verification |
| **Operational Admin** | `admin1@sabziwala.demo` | Use on Admin Dashboard (`http://localhost:5173`) |
| **Super Admin** | `superadmin@sabziwala.demo` | Full Admin Dashboard access |

### Build Android APK via GitHub Actions (3 Steps — Zero File Edits)
1. Open your GitHub repository → **Actions** tab → select **Build Android APK** → click **Run workflow**.
2. In the **`api_base_url`** input box, enter **`https://aounraza379-sabzi-wala-api.hf.space`** (or your local/custom backend URL) and click **Run workflow**.
3. Wait for the job to finish (~3–4 minutes), download the **`sabzi-wala-apk`** artifact from the run summary, unzip **`app-release.apk`**, and install it on your Android phone.

---

The repository contains three coordinated applications backed by Supabase (PostgreSQL + Auth + Storage) and Firebase Cloud Messaging (FCM):

- **Backend API & Async Worker (`backend/`):** FastAPI (Python 3.11), raw parameterized SQLAlchemy (`sabziwala_api_role`), `READ COMMITTED` transactions, single-worker timer/outbox/monitor/reconciliation daemon, and `pytest -n 4` suite.
- **Admin Web Dashboard (`admin/`):** React 19 + TypeScript + Vite SPA for `operational_admin` and `super_admin` moderation, verification, escalations, disputes, taxonomy, and audit logs.
- **Unified Mobile App (`mobile/`):** Flutter (Material 3) supporting Guest, Customer, and Seller modes in English (LTR) and Urdu (RTL).

---

## Prerequisites

- **Python 3.11** (Backend API, Worker, DB/API/Worker tests)
- **Node.js 20+ & npm** (Admin Web Dashboard)
- **Flutter SDK** (`>=3.13.5 <4.0.0` Dart SDK; Mobile app)
- **Supabase Project** (PostgreSQL, Auth JWKS, and private Storage buckets `verification-docs` and `dispute-evidence`)

---

## 1. Backend API & Worker (`backend/`)

### Environment & Dependencies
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

### Database Migrations (`001`–`009`)
Applies all 37 tables, RLS policies, `sabziwala_api_role`, and `SECURITY DEFINER` stock trigger using `MIGRATION_DATABASE_URL`:
```powershell
python backend/migrate.py
```

### Run the FastAPI Server
> **Windows tip:** Always run `python -m uvicorn` (not bare `uvicorn`), because Windows Application Control can block pip-generated `.exe` launchers. Use `--host 0.0.0.0` so a physical Android phone on the same Wi-Fi can reach the API.

**Windows PowerShell (recommended for Admin + Phone on same Wi-Fi):**
```powershell
# .\.venv\Scripts\Activate.ps1
cd backend; python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

**macOS / Linux (POSIX):**
```bash
cd backend && python3 -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

Health checks:
- Local PC: `GET http://127.0.0.1:8000/health` and `GET http://127.0.0.1:8000/health/db` (verifies `db_role == "sabziwala_api_role"`)
- Phone on same Wi-Fi: `GET http://<YOUR_PC_WIFI_IP>:8000/health` (find your IP with `ipconfig`)

### Run the Background Worker
Processes order timers (`scheduled_jobs`), notification outbox (`notification_outbox` -> FCM HTTP v1), 60s SLA monitors, and anonymization reconciliation under a single-worker lockfile:

**Windows PowerShell:**
```powershell
cd backend; python -m app.worker
```

**macOS / Linux (POSIX):**
```bash
cd backend && python3 -m app.worker
```

### Operational CLI & Demo Scripts
- **Seed initial `super_admin` (idempotent):**
  ```powershell
  python scripts/seed_super_admin.py --user-id <SUPABASE_AUTH_UUID> --email admin@sabziwala.pk
  ```
- **Seed demo test accounts + sample shops (idempotent; password `Demo@12345`):**
  ```powershell
  python scripts/seed_demo_accounts.py
  ```
  Creates `customer1@sabziwala.demo`, `customer2@sabziwala.demo`, `seller1@sabziwala.demo` (verified), `seller2@sabziwala.demo` (verified), `seller3@sabziwala.demo` (pending verification), `admin1@sabziwala.demo`, and `superadmin@sabziwala.demo`.
- **Reconcile pending account anonymizations:**
  - Windows PowerShell: `cd backend; python -m app.ops.reconcile_anonymization --all`
  - POSIX: `cd backend && python3 -m app.ops.reconcile_anonymization --all`
- **Run full rolled-back backend E2E demo (zero persisted rows):**
  ```powershell
  python scripts/run_backend_demo.py
  ```

### Run Backend Tests (`pytest -n 4`)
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

Import smoke-check:
- Windows PowerShell: `cd backend; python -c "import app.main"`
- POSIX: `cd backend && python3 -c "import app.main"`

---

## 2. Admin Web Dashboard (`admin/`)

### Environment Setup
Create `admin/.env` (never commit secrets) with:
```env
VITE_API_BASE_URL=http://127.0.0.1:8000
VITE_SUPABASE_URL=https://YOUR_PROJECT_REF.supabase.co
VITE_SUPABASE_ANON_KEY=YOUR_SUPABASE_ANON_KEY
```

### Install, Run & Build
**Windows PowerShell:**
```powershell
cd admin; npm install
cd admin; npm run dev
cd admin; npm run build
```

**macOS / Linux (POSIX):**
```bash
cd admin && npm install
cd admin && npm run dev
cd admin && npm run build
```

### Run Admin Tests (Vitest)
**Windows PowerShell:**
```powershell
cd admin; npx vitest run
```

**macOS / Linux (POSIX):**
```bash
cd admin && npx vitest run
```

---

## 3. Unified Flutter Mobile App (`mobile/`)

### Generate Localizations & Install Packages
**Windows PowerShell:**
```powershell
$env:TEMP = "E:\flutter_tmp"; $env:TMP = "E:\flutter_tmp"
cd mobile; flutter pub get
cd mobile; flutter gen-l10n
```

**macOS / Linux (POSIX):**
```bash
cd mobile && flutter pub get && flutter gen-l10n
```

### Run on Emulator / Device (`--dart-define`)
Android emulator reaches host `localhost:8000` via `http://10.0.2.2:8000` (the default `API_BASE_URL`).

**Windows PowerShell:**
```powershell
cd mobile; flutter run `
  --dart-define=API_BASE_URL=http://10.0.2.2:8000 `
  --dart-define=SUPABASE_URL=https://YOUR_PROJECT_REF.supabase.co `
  --dart-define=SUPABASE_ANON_KEY=YOUR_SUPABASE_ANON_KEY
```

**macOS / Linux (POSIX):**
```bash
cd mobile && flutter run \
  --dart-define=API_BASE_URL=http://10.0.2.2:8000 \
  --dart-define=SUPABASE_URL=https://YOUR_PROJECT_REF.supabase.co \
  --dart-define=SUPABASE_ANON_KEY=YOUR_SUPABASE_ANON_KEY
```

### Cloud Android APK Build (No Android Studio Required)
If you don't have Android Studio installed locally, `.github/workflows/android-apk.yml` builds a downloadable release `.apk` on GitHub Actions:
1. In GitHub **Settings → Secrets and variables → Actions**, add:
   - Secrets: `SUPABASE_URL`, `SUPABASE_ANON_KEY`
   - Variable: `API_BASE_URL` (e.g. `http://<YOUR_PC_STATIC_WIFI_IP>:8000` or your hosted HTTPS backend URL)
2. Go to **Actions → Build Android APK → Run workflow** (or push to `main` / `task-*`).
3. Download the `sabzi-wala-apk` artifact, unzip `app-release.apk`, and install on your Android phone.
4. *(Home Wi-Fi tip)* Give your PC a **fixed/static IPv4 address** in Windows Wi-Fi settings (or router DHCP reservation) so the IP baked into the APK does not change when your router renews leases.

### Analyze & Run Mobile Tests
**Windows PowerShell:**
```powershell
$env:TEMP = "E:\flutter_tmp"; $env:TMP = "E:\flutter_tmp"
cd mobile; flutter analyze
cd mobile; flutter test -r expanded
```

**macOS / Linux (POSIX):**
```bash
cd mobile && flutter analyze && flutter test -r expanded
```

---

## Demo & Share Online Anywhere (Cloudflare Quick Tunnel — Free)

Share your local Sabzi Wala backend (and optionally the Admin Dashboard) with anyone on any network (4G/5G, different Wi-Fi, remote reviewers) with **zero credit card, zero account, and zero code edits**.

> **How it works:** Cloudflare Quick Tunnel generates a free temporary HTTPS URL (`https://<random-words>.trycloudflare.com`) that forwards traffic straight to your local FastAPI server. When you close the tunnel window, the URL stops working.

### Step 1: One-Time Install (`cloudflared`)
Run once in **Windows PowerShell** (then open a fresh PowerShell window so `cloudflared` is on your `PATH`):
```powershell
winget install --id Cloudflare.cloudflared
```

### Step 2: Start FastAPI Backend in Fast Demo Mode (No `--reload`)
Open **Terminal 1** in the repo root:
```powershell
cd backend; python -m app.run_server
```
*(Uses `WindowsSelectorEventLoopPolicy` automatically so `psycopg` async works cleanly on Windows without `--reload`. Optional: in another terminal, run `cd backend; python -m app.worker` if you want live order timers during the demo.)*

### Step 3: Start the Cloudflare Quick Tunnel for the Backend
Open **Terminal 2**:
```powershell
cloudflared tunnel --url http://localhost:8000
```
Wait a few seconds and copy the generated HTTPS URL printed in the box, e.g.:
`https://quick-green-tomato.trycloudflare.com`

Quick check in any browser (even on mobile data):
`https://YOUR-BACKEND-TUNNEL.trycloudflare.com/health` → `{"status":"ok"}`

### Step 4: Start the Admin Dashboard Pointed at the Tunnel URL
Open **Terminal 3** in the repo root (no need to edit `admin/.env` or source code):
```powershell
$env:VITE_API_BASE_URL = "https://YOUR-BACKEND-TUNNEL.trycloudflare.com"
cd admin; npm run dev
```
- Local access: open `http://localhost:5173`.
- **Optional — share the Admin Web Panel online too:** open **Terminal 4** and run:
  ```powershell
  cloudflared tunnel --url http://localhost:5173
  ```
  Share the second `https://....trycloudflare.com` URL with your reviewer. (`admin/vite.config.ts` and FastAPI CORS already allow `https://*.trycloudflare.com`.)

### Step 5: Point Flutter Mobile or Cloud APK at the Tunnel URL
- **Option A — Run Flutter locally (Web / Emulator / USB device):**
  ```powershell
  cd mobile; flutter run `
    --dart-define=API_BASE_URL=https://YOUR-BACKEND-TUNNEL.trycloudflare.com `
    --dart-define=SUPABASE_URL=https://YOUR_PROJECT_REF.supabase.co `
    --dart-define=SUPABASE_ANON_KEY=YOUR_SUPABASE_ANON_KEY
  ```
- **Option B — Build a shareable Android APK on GitHub Actions (No Android Studio needed):**
  1. Open your GitHub repo → **Actions → Build Android APK → Run workflow**.
  2. Paste `https://YOUR-BACKEND-TUNNEL.trycloudflare.com` into the **`api_base_url`** input box and click **Run workflow**.
  3. Download the `sabzi-wala-apk` artifact (~3–4 min), unzip `app-release.apk`, and send it to anyone to install and test from any network while your tunnel is running.

---

## Additional Documentation

- [DEPLOYMENT.md](DEPLOYMENT.md) — Production deployment runbook (Supabase, FastAPI + Worker, Admin Web, Flutter Android release, and pre-launch checklist).
- [FYP_FINAL_REPORT.md](FYP_FINAL_REPORT.md) — System architecture summary, M0–M20 milestone & test-suite matrix, MVP cut-line exclusions, and manual PRD verification checklist.
