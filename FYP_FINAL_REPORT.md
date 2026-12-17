# Sabzi Wala — FYP Final Report & Verification Summary

## 1. System Architecture Summary

**Sabzi Wala** is a hyperlocal Cash-on-Delivery (COD) marketplace for fresh produce in Faisalabad, Pakistan, built across four coordinated layers:

1. **PostgreSQL + Supabase (`backend/migrations/001`–`007`):**
   - **37 relational tables** covering users/roles, Faisalabad geography, seller profiles/opening hours/service areas, global product taxonomy & versioning, dual-mode seller listings (`NUMERICAL` vs `TOGGLE`), 1-seller carts, 16-state orders, 1-to-1 stock reservations/restores (`stock_movements`), OP-05 unavailable-item proposals, disputes/COD discrepancies/private evidence, verified reviews, bilingual notifications/outbox, scheduled jobs, and admin audit logs.
   - Least-privilege runtime role **`sabziwala_api_role`** with Row-Level Security (RLS) and `SECURITY DEFINER` stock reversal validation trigger (`fn_validate_stock_movement_reversal`).
   - Private Supabase Storage buckets (`verification-docs`, `dispute-evidence`) accessed exclusively via 5-minute signed URLs.

2. **FastAPI Backend & Async Worker (`backend/`):**
   - **One `READ COMMITTED` transaction per request** (`get_db`), deterministic lock ordering (`user_profiles -> seller_profiles -> orders -> scheduled_jobs -> seller_listings (ORDER BY id) -> stock_movements`), and `Decimal` (`ROUND_HALF_UP`) money / 3-decimal quantity arithmetic.
   - **JWKS JWT verification** (`ES256`/`RS256` only) paired with PostgreSQL role/status gating (`GET /api/v1/auth/me`) and `Idempotency-Key` atomic checkout.
   - **Single-instance Background Worker** (`app/worker/`): OS file-locked timer poller (`OP01_SELLER_RESPONSE`, `OP02_PREP_SLA`, `OP03_PREP_CANCEL_ADMIN`, `OP05_UNAVAILABLE_TIMEOUT`, `OP06_HANDOVER_AUTOCOMPLETE`, `OP07_MISSED_SLOT_CHECK`, `D20_MODIFICATION_TIMEOUT`, `OP04_DISPATCH_INTERCEPT`), sequential `notification_outbox` -> FCM HTTP v1 dispatcher, 60s advisory-locked SLA monitor sweep, and Auth/Storage anonymization reconciliation.

3. **React Admin Web Dashboard (`admin/`):**
   - Vite + React 19 + TypeScript SPA gated by PostgreSQL `operational_admin` and `super_admin` roles.
   - Seller verification queue with 5-minute signed document preview, global product suggestion approvals, listing/review/account moderation, prep-cancel escalations, complaints, COD discrepancies, failed-handover verification, Super-Admin user management, platform settings, Faisalabad taxonomy, and audit log viewer.

4. **Unified Flutter Mobile App (`mobile/`):**
   - Single Material 3 codebase supporting **Guest Mode**, **Customer Mode**, and **Seller Mode** with drawer mode switching and bilingual **English (LTR) / Urdu (RTL)** localization synced to `PATCH /api/v1/account/profile`.
   - Full lifecycle coverage: guest discovery & price comparison, in-memory guest cart merge on sign-in, immediate COD checkout, seller onboarding/setup/catalogue/dual-stock/fulfilment + single-screen handover COD check, 2-hour issue window complaints/COD discrepancies with private evidence upload & preview, verified reviews (`can_review && !complaint_open`), bilingual notifications feed, and FCM device token lifecycle.

---

## 2. Milestone & Test-Suite Matrix (`M0`–`M20`)

### Milestone Completion Summary

| Milestone | Scope | Status |
|---|---|---|
| **M0** | Spec alignment (`05` v1.7, `06` v1.5) & workspace scaffold | Complete |
| **M1** | One transaction per request, Auth/JWKS, RBAC, geography, anonymization | Complete |
| **M2** | Seller onboarding, signed upload URLs, profile, availability, hours, service areas, categories | Complete |
| **M3** | Seller listings, `stock_mode` lock (`409 UNRESOLVED_RESERVATIONS_EXIST`), global version ack, 1-seller cart & merge | Complete |
| **M4** | Atomic COD `IMMEDIATE` checkout (`Idempotency-Key`, 3-order cap), order views, shared event writer | Complete |
| **M5a** | Seller accept (stock reserve), reject, start-preparing, ready-for-pickup, dispatch, customer pre-prep cancel | Complete |
| **M5b** | Single-screen handover + COD check, failed handover, prep-cancel request/respond, emergency cancel, confirm-received | Complete |
| **M6** | Unavailable items (OP-05) proposals & all 3 `unavailable_pref` branches | Complete |
| **M7** | Background worker part 1: timer poller, retry backoff, crash recovery, OS single-worker lock | Complete |
| **M8** | Background worker part 2: outbox -> FCM HTTP v1 dispatcher, 60s monitor sweep, anonymization reconciler | Complete |
| **M9** | 2h issue window complaints, COD discrepancies, private evidence signed URLs, verified reviews, notifications feed | Complete |
| **M10** | Admin APIs (`operational_admin` vs `super_admin` RBAC), audit logs, `scripts/seed_super_admin.py` | Complete |
| **M11** | Backend E2E rolled-back demo script (`scripts/run_backend_demo.py`) & hardening | Complete |
| **M12–M15** | React Admin Web Dashboard: auth gating, verification queue, global library, moderation, escalations, disputes, failed handovers, super-admin tools | Complete |
| **M16** | Flutter bootstrap: auth persistence, lockout/restriction gating, EN/UR RTL, mode switcher | Complete |
| **M17** | Flutter Customer & Guest Mode: discovery, price compare, guest cart merge, COD checkout, live order tracking | Complete |
| **M18** | Flutter Seller Mode: onboarding docs, setup/hours/areas, catalogue/dual stock, 5-tab orders, single-screen handover COD | Complete |
| **M19** | Flutter Disputes, signed-URL evidence, verified reviews, bilingual notifications feed & FCM token lifecycle | Complete |
| **M20** | Full E2E widget lifecycle suite, `pubspec.yaml` & ARB copy polish, `README.md`, `DEPLOYMENT.md`, & `FYP_FINAL_REPORT.md` | Complete |

### Automated Test Suite Matrix

| Suite | Location | Passing Count | Scope & Isolation |
|---|---|---|---|
| **DB / Trigger / RLS** | `tests/db/test_stock_trigger.py` | **6 / 6** | Live Supabase as `sabziwala_api_role`: `stock_movements` reversal trigger, RLS, `public` ACL checks |
| **Backend API** | `tests/api/` (16 files) | **122 / 122** | Auth/JWT/RBAC, rate limits, discovery, account deletion, real-DB persistence, seller setup/listings, cart, checkout concurrency, M5a/M5b/M6 lifecycle, disputes/reviews/notifications, admin matrix, demo hardening |
| **Background Worker** | `tests/worker/` (2 files) | **27 / 27** | Timer expiry/retries/crash recovery (`test_worker_timers_m7.py` 15), outbox/FCM/monitors/reconciliation (`test_worker_m8.py` 12); mocked clock, zero real sleeps |
| **Admin Web (Vitest)** | `admin/src/test/` (16 files) | **104 / 104** | API client, validation, auth gating & session login, seller verification, global library, moderation, escalations, complaints, COD discrepancies, failed handovers, users, settings, taxonomy, audit logs |
| **Mobile (Flutter)** | `mobile/test/` (13 files) | **44 unit/widget + 3 E2E journeys** | API client, auth/lockout gating, mode & EN/UR RTL, customer/seller/dispute/notification state & screens, plus `e2e_full_lifecycle_test.dart` covering full marketplace lifecycle, dispute/evidence/RTL/sign-out ordering, and gating |

---

## 3. Known MVP Cut-Line Exclusions (`FYP Stretch`)

Per `docs/03_PRD_AND_MVP.md` §7.2 and `docs/06_API_SPECIFICATIONS.md`, the following `FYP Stretch` / `Phase 2 Seam` items were intentionally excluded to protect the core COD marketplace lifecycle:

1. **Scheduled delivery slots (`SCHEDULED` orders & `GET /api/v1/sellers/{seller_id}/delivery-slots`):** Rejected with `422 VALIDATION_ERROR` (`details.reason = "SCHEDULED_NOT_SUPPORTED"`); `IMMEDIATE` COD checkout is supported end-to-end.
2. **Post-acceptance order modifications & dispatch intercept (`POST /orders/{id}/modifications`, `POST /orders/{id}/dispatch-intercept` and seller respond routes):** Pre-prep customer cancel and prep-cancel escalation flows are implemented instead.
3. **Seller revised-ETA endpoint (`POST /api/v1/seller/orders/{id}/revised-eta`):** Initial ETA on accept and revised ETA on dispatch are supported.
4. **Composite weighted discovery ranking (`40% Distance + 35% Rating + 25% Reliability`):** Discovery ranks Open Now shops nearest-first via Haversine distance (`Closed` / `Vacation` grayed at bottom). Super-Admin weight tuning remains persisted in `platform_settings`.
5. **Admin monitoring & bulk endpoints (`GET /admin/orders/monitoring`, `GET /admin/customers/op09-review-queue`, `POST /admin/global-products/bulk-update`):** Excluded as `FYP Stretch`.
6. **Voice catalogue (`GET /api/v1/sellers/{seller_id}/voice-catalogue`):** Deferred `Phase 2 Seam`.

---

## 4. Manual PRD Screen-by-Screen Verification Checklist

Use this checklist for live device & browser QA before final FYP demonstration:

### A. Guest Mode (Mobile)
- [ ] Launch app unauthenticated -> tap **Continue as Guest**.
- [ ] Select Faisalabad area or set manual Lat/Lng -> verify Open shops rank nearest-first and Closed/Vacation shops appear grayed at bottom.
- [ ] Search `aloo` / `pyaz` -> verify matching shops & products and **Compare Prices** screen.
- [ ] Open a shop -> inspect items & reviews tabs -> tap **Add** to build an in-memory guest cart.
- [ ] Attempt checkout from Cart tab -> verify prompt to sign in -> sign in and confirm guest cart merges via `POST /api/v1/cart/merge`.

### B. Customer Mode (Mobile)
- [ ] Add/select delivery address and valid Pakistani phone (`+923XXXXXXXXX` / `03XXXXXXXXX`).
- [ ] Place `IMMEDIATE` COD order -> confirm order appears in **Orders -> Active** with `PLACED`, `COD_PENDING`, and masked contact phone until active fulfilment.
- [ ] Cancel a `PLACED` order pre-prep -> confirm instant `CANCELLED` status.
- [ ] On `AWAITING_CUSTOMER_ITEM_APPROVAL` (OP-05), approve or reject seller's unavailable-item proposal.
- [ ] Once `DELIVERED_PENDING_CONFIRM`, tap **Confirm Received** -> status transitions to `COMPLETED`.
- [ ] Within 2-hour issue window: submit a complaint or COD discrepancy with attached evidence (<= 5 MB), preview via signed URL, and confirm **Leave Verified Review** is blocked while `complaint_open = true`.
- [ ] On an order without open complaints (`can_review = true`), submit a 1–5 star verified review.
- [ ] Open **Notifications** bell -> verify unread badge, EN/UR text, tap to deep-link to order detail, and **Mark all read**.
- [ ] Toggle **English / اردو** in navigation drawer -> verify immediate RTL layout switch and persistence across restart.

### C. Seller Mode (Mobile)
- [ ] Switch to **Seller Mode** via drawer (`NONE` -> submit onboarding with >= 1 verification document -> `PENDING_VERIFICATION` -> upload additional docs if needed).
- [ ] After Admin approval (`VERIFIED_ACTIVE`), configure Shop Profile, Availability (manual open, 2h temp close, vacation), Opening Hours, and Faisalabad Service Areas.
- [ ] Import from Global Products or suggest a new global product; create `NUMERICAL` and `TOGGLE` listings; verify `409` dialog when attempting to switch `stock_mode` with active reservations.
- [ ] Manage 5-tab **Orders** queue (`New`, `Preparing`, `Ready / Out`, `Completed`, `Cancelled`): Accept (reserving stock), Start Preparing, Ready for Pickup / Dispatch, or mark Unavailable Items.
- [ ] Complete **Handover & COD Check** on one screen (cash received toggle, collected cash PKR, optional discrepancy note) or report **Failed Handover** with optional stock restore.

### D. Admin Web Dashboard (`admin/`)
- [ ] Sign in as `operational_admin` -> verify Super-Admin tabs (Admin Users, Platform Settings, Taxonomy, Audit Logs) are hidden and guarded.
- [ ] Review **Seller Verification Queue**, open 5-minute signed document viewer, and Approve/Reject a seller.
- [ ] Approve/reject **Global Product Suggestions** and moderate a listing/review (`POST /admin/listings/{id}/moderate`, `/reviews/{id}/moderate`).
- [ ] Resolve a **Prep-Cancel Escalation**, **Complaint**, **COD Discrepancy**, and **Failed Handover** verification.
- [ ] Sign in as `super_admin` -> manage Admin Users, update Platform Settings (weight sum `1.000`), manage Faisalabad Areas/Categories, and inspect **Audit Logs** (`before_json` / `after_json`).
