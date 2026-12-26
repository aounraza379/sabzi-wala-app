# Sabzi Wala — Production Deployment Runbook

This runbook covers deploying all four components of Sabzi Wala:
1. **Supabase** (PostgreSQL migrations `001`–`009`, `sabziwala_api_role`, RLS, private Storage buckets + `shop-images`, Auth JWKS)
2. **FastAPI Backend & Single Background Worker** (Hugging Face Spaces Gradio + ZeroGPU via `backend/space_app.py`, or Docker via `backend/Dockerfile` + `backend/start.sh`)
3. **React Admin Web Dashboard (`admin/`)** (Vercel Hobby static hosting at `https://sabzi-wala-admin.vercel.app`)
4. **Flutter Android App (`mobile/`)** (GitHub Actions release APK build, FCM setup, and pre-launch checklist)

> **Live Free-Tier Checkpoint (Dec 2026):**
> - **Backend API + Worker:** `https://aounraza379-sabzi-wala-api.hf.space` (Hugging Face Spaces — Gradio `6.34.0` + ZeroGPU `zero-a10g`, since HF free tier gates Docker/`cpu-basic` behind PRO; redeploy with `.\scripts\push_backend_to_hf_space.ps1 -HfUsername aounraza379`).
> - **Admin Web Dashboard:** `https://sabzi-wala-admin.vercel.app` (Vercel Hobby, linked to `aounraza379/sabzi-wala-app` with `rootDirectory: admin`).
> - **CORS:** `ADMIN_WEB_URL=https://sabzi-wala-admin.vercel.app` and `CORS_ORIGINS=https://sabzi-wala-admin-aounraza379s-projects.vercel.app` configured on the Space.

---

## 1. Supabase Setup (PostgreSQL, Auth, Storage)

### 1.1 PostgreSQL Migrations (`001`–`007`) & `sabziwala_api_role`
1. Provision a Supabase project and collect:
   - **Direct owner connection string** (`:5432`) -> `MIGRATION_DATABASE_URL` (used **only** for running migrations; never used at runtime).
   - **Supavisor transaction pooler connection string** (`:6543`) for `sabziwala_api_role` -> `DATABASE_URL`.
2. Run migrations from the repo root:
   ```powershell
   python backend/migrate.py
   ```
   This applies `backend/migrations/001` through `007`:
   - Creates all 37 tables, constraints, and `sabziwala_api_role`.
   - Enables Row-Level Security (RLS) across protected tables.
   - Installs `SECURITY DEFINER` stock trigger `fn_validate_stock_movement_reversal()` owned by `sabziwala_stock_lock_owner`.
3. Verify `GET /health/db` after starting the API returns `"db_role": "sabziwala_api_role"`.

### 1.2 Private Storage Buckets
Create **two private** Storage buckets in the Supabase Dashboard (public access **disabled**):
1. **`verification-docs`** — Seller onboarding/additional verification documents (max **2 MiB**, allowed MIME types: `image/jpeg`, `image/png`, `image/webp`).
2. **`dispute-evidence`** — Customer/seller dispute & review evidence files (max **5 MiB**, allowed MIME types: `image/jpeg`, `image/png`, `image/webp`, `application/pdf`).

Both buckets are accessed exclusively via short-lived signed URLs (`300` seconds) generated server-side using `SUPABASE_SERVICE_ROLE_KEY`. Never expose raw `storage_path` values or service-role keys to clients.

### 1.3 Supabase Auth & JWKS
- Configure Email/Password authentication and email confirmation/reset redirect URLs in Supabase Auth.
- Set `SUPABASE_JWKS_URL` to `https://<PROJECT_REF>.supabase.co/auth/v1/.well-known/jwks.json`.
- Backend JWT verification strictly allows `ES256` and `RS256` algorithms via JWKS (`backend/app/core/security.py`).
- **Never** grant roles via JWT `user_metadata`; all roles and `is_banned` / `is_restricted` checks are read from PostgreSQL `user_profiles` and `user_roles`.

---

## 2. FastAPI Backend & Async Worker (`backend/`)

### 2.1 Production Environment Variables
Configure in your deployment platform secrets manager (never commit `.env`):

| Variable | Required | Notes |
|---|---|---|
| `APP_ENV` | Yes | Set to `production` |
| `DATABASE_URL` | Yes | `sabziwala_api_role` on Supavisor `:6543` (`?prepared_statement_cache_size=0`) |
| `MIGRATION_DATABASE_URL` | Migrations only | Direct `:5432` owner connection; omit from runtime API/worker containers if desired |
| `SUPABASE_URL` | Yes | `https://<PROJECT_REF>.supabase.co` |
| `SUPABASE_JWKS_URL` | Yes | `https://<PROJECT_REF>.supabase.co/auth/v1/.well-known/jwks.json` |
| `SUPABASE_SERVICE_ROLE_KEY` | Yes (prod) | Used **only** for Storage signed URLs and Auth admin disable/deletion cleanup — never for SQL |
| `ADMIN_WEB_URL` | Yes | Exact HTTPS origin of the Admin Web SPA (CORS allow-origin) |
| `TRUST_PROXY_HEADERS` | Behind proxy | `true` when behind a trusted reverse proxy / load balancer for client IP rate limiting |
| `ENABLE_IN_PROCESS_WORKER` | Yes | Keep `false` in production; run the worker as a dedicated process |
| `WORKER_LOCKFILE_PATH` | Optional | Defaults to `/tmp/sabziwala_worker.lock` (POSIX) or `<tempdir>/sabziwala_worker.lock` (Windows) |
| `FCM_PROJECT_ID` | Yes (push) | Firebase project ID for FCM HTTP v1 |
| `GOOGLE_APPLICATION_CREDENTIALS` | Yes (push) | Path to Firebase service account JSON with `firebase.messaging` permission |

### 2.2 Running the API & Single Worker
- **API server (ASGI):**
  ```bash
  cd backend && uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 2
  ```
- **Dedicated Background Worker (exactly 1 instance):**
  ```bash
  cd backend && python -m app.worker
  ```
  - Enforces single-instance execution via OS file lock (`fcntl.flock` on POSIX, `msvcrt.locking` on Windows) plus PostgreSQL advisory lock on the 60s monitor sweep.
  - Polls `scheduled_jobs` (`5s`), `notification_outbox` (`2s` -> FCM HTTP v1), 60s SLA monitors, and anonymization reconciliation (`60s`).
  - Do **not** run multiple worker replicas without keeping `ENABLE_IN_PROCESS_WORKER=false` on the API replicas.

### 2.3 Post-Deploy Operational CLI Commands
1. **Seed initial `super_admin`:**
   Create the admin user in Supabase Auth first, copy their UUID, and run:
   ```bash
   python scripts/seed_super_admin.py --user-id <SUPABASE_AUTH_UUID> --email admin@sabziwala.pk
   ```
2. **Manual anonymization reconciliation (if Storage/Auth cleanup ever fell behind):**
   ```bash
   cd backend && python -m app.ops.reconcile_anonymization --all
   ```

---

## 3. React Admin Web Dashboard (`admin/`)

### 3.1 Build Configuration
Set compile-time Vite variables (either in CI environment or `admin/.env.production`, never committed):
```env
VITE_API_BASE_URL=https://api.sabziwala.pk
VITE_SUPABASE_URL=https://YOUR_PROJECT_REF.supabase.co
VITE_SUPABASE_ANON_KEY=YOUR_SUPABASE_ANON_KEY
```

### 3.2 Build & Static Hosting
```bash
cd admin && npm ci && npm run build
```
- Outputs static bundle to `admin/dist/`.
- Deploy `admin/dist/` to any HTTPS static host (Vercel, Netlify, Cloudflare Pages, or Nginx) with SPA fallback rewrite (`/* -> /index.html`).
- Ensure `ADMIN_WEB_URL` on the FastAPI backend matches the exact deployed Admin origin (scheme + host, no trailing slash).

---

## 4. Flutter Android Release (`mobile/`)

### 4.1 Firebase Cloud Messaging (FCM) Setup
- Add the Android app (`com.sabziwala.app`) in Firebase Console, download `google-services.json`, and place it in `mobile/android/app/google-services.json` (excluded from git if containing project secrets, or managed per release pipeline).
- On the backend/worker, configure `FCM_PROJECT_ID` and `GOOGLE_APPLICATION_CREDENTIALS` pointing to the Firebase service account JSON so `notification_outbox` pushes reach Android devices.

### 4.2 Release Build (`APK` / `App Bundle`)
Pass production runtime endpoints via `--dart-define` (never embed `SUPABASE_SERVICE_ROLE_KEY`):

```bash
cd mobile && flutter pub get && flutter gen-l10n
cd mobile && flutter build appbundle --release \
  --dart-define=API_BASE_URL=https://api.sabziwala.pk \
  --dart-define=SUPABASE_URL=https://YOUR_PROJECT_REF.supabase.co \
  --dart-define=SUPABASE_ANON_KEY=YOUR_SUPABASE_ANON_KEY
```
*(For direct sideload APK testing, replace `appbundle` with `apk`.)*

---

## 5. Pre-Launch Checklist

- [ ] **Delete dev/test accounts** in Supabase Auth & PostgreSQL (specifically remove any seeded/dev `test@gmail.com` or test seller accounts before go-live).
- [ ] Verify `APP_ENV=production`, `ENABLE_IN_PROCESS_WORKER=false`, and `TRUST_PROXY_HEADERS` matches your proxy topology.
- [ ] Confirm `GET /health/db` reports `"db_role": "sabziwala_api_role"` and `MIGRATION_DATABASE_URL` is not exposed to runtime services.
- [ ] Confirm `verification-docs` and `dispute-evidence` buckets are **private** in Supabase Storage and `SUPABASE_SERVICE_ROLE_KEY` is set on the backend.
- [ ] Confirm `FCM_PROJECT_ID` and `GOOGLE_APPLICATION_CREDENTIALS` are active on the single worker instance and test a push notification on a physical Android device.
- [ ] Seed production `super_admin` via `scripts/seed_super_admin.py` and verify login on the deployed Admin Web Dashboard (`ADMIN_WEB_URL`).
- [ ] Verify `platform_settings` (default commission rate, platform fee, delivery radius, issue window) in the Admin Super-Admin settings page.
