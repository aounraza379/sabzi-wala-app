# ROADMAP — milestones to FYP completion
Specs: `docs/06_API_SPECIFICATIONS.md` (v1.5) section numbers below. Skip every `FYP Stretch` endpoint. After finishing a milestone, tick it here (Architect does this after the user confirms tests passed and merged).
**Risk:** LOW = agent may proceed alone. HIGH = stop at "Please have this reviewed" and wait for the user/external review before merging.
**DEMO SLICE** (browse → cart → order → seller accepts → handover → COMPLETED, via API) is reached after M5b.

## STANDARD PROMPT (use for every milestone, replace {N})
> Read AGENTS.md, .agents/rules, PROJECT_STATE.md, PROGRESS.md, ROADMAP.md, TASK_TEMPLATE.md. Use the **architect** subagent to write a short plan for Milestone {N}; then the **builder** subagent to implement it on branch `task-m{N}-<short-name>`; then the **reviewer** subagent to verify it against the acceptance criteria. Follow AGENTS.md rules 9–15. For HIGH-risk milestones stop at the "Please have this reviewed" list.

---
## BACKEND

### M0 — Merge Task 1B (user action, no agent)
Verify persistence (see chat instructions). If data is NOT saved, do M1 first and merge 1B after M1. Do not merge 1B before this is settled.

### M1 — One transaction per request (HIGH, review)
- **Goal:** every request uses one transaction that commits on success and rolls back on error; no route contains transaction-state branching.
- **Files:** `core/db.py`, `api/deps.py`, `api/v1/auth.py`, `api/v1/account.py`, `services/anonymization.py`, `tests/api/conftest.py`, new `tests/api/test_persistence.py`.
- **Acceptance:** `grep -rn "in_transaction" backend/app` returns nothing; a persistence test uses the REAL `get_db` (not overridden) with one fixed test-user UUID and proves via a second connection that `PATCH /account/profile` and first-login `/auth/me` rows are committed; account deletion commits BEFORE the external Auth/Storage cleanup runs; empty `PATCH /account/addresses/{id}` returns 422; all existing tests still pass (`tests/api`, `tests/db`).
- **Prompt:** STANDARD with N=1.

### M2 — Seller setup (MEDIUM)
- **Goal:** `06` §5 except listings: `onboarding/upload-url`, `onboarding`, `verification/additional`, seller `profile` GET/PATCH, `availability`, `opening-hours` PUT, `service-areas` PUT, `categories` CRUD, `global-products` GET, `global-product-suggestions` POST.
- **Files:** `api/v1/seller.py`, `schemas/seller.py`, `services/storage.py` (signed URLs via service-role key, mocked in tests), tests `tests/api/test_seller_setup.py`.
- **Acceptance:** onboarding creates seller_profiles + `seller` role + BASIC request + documents + `SELLER_MODE_ACTIVATED`; MIME/size validation (2 MB); hours non-overlapping, `close>open`; areas must belong to the seller's city; category delete blocked while listings use it; ownership checks (403); `require_seller` gates every route; document how to approve a test seller with one SQL statement (demo).
- **Prompt:** STANDARD with N=2.

### M3 — Catalogue + cart (MEDIUM; stock_mode lock = HIGH)
- **Goal:** `06` §5 listings (GET/POST/PATCH/DELETE, `acknowledge-global-version`) and §6 cart (GET, PUT items, DELETE item, DELETE cart, merge). No delivery-slots (Stretch).
- **Files:** `api/v1/seller_listings.py`, `api/v1/cart.py`, schemas, tests.
- **Acceptance:** `PATCH listings` `stock_mode` change returns 409 `UNRESOLVED_RESERVATIONS_EXIST` using the exact query in `06` §5.1 (test with seeded `stock_movements`); TOGGLE⇒`stock_qty NULL`, NUMERICAL⇒`>=0`; soft delete never hard-deletes; one-seller cart conflict 409 and `confirm_seller_switch`; merge; `effective_is_available`. **Review the `PATCH listings` code before merging.**
- **Prompt:** STANDARD with N=3.

### M4 — Checkout and order views (HIGH, review)
- **Goal:** `06` §7: `POST /orders` (+ `Idempotency-Key`), `GET /orders`, `GET /orders/{id}`, `GET /seller/orders`, `GET /seller/orders/{id}`; shared helper that writes `order_status_history` + bilingual `notifications` + `notification_outbox` + `scheduled_jobs` in the same transaction.
- **Files:** `services/orders/placement.py`, `services/order_events.py`, `schemas/orders.py`, `api/v1/orders.py`, `api/v1/seller_orders.py`, `tests/api/test_checkout.py`.
- **Acceptance:** exact steps of `06` §7.1 and lock order 1→2→5; checkout does NOT change `stock_qty` and inserts zero `stock_movements`; replay returns 200 + `X-Idempotency-Replay`; any parameter difference → 409 `IDEMPOTENCY_CONFLICT`; 4th concurrent `PLACED` → 409; two simultaneous checkouts with the same key → exactly one order (real concurrent test); concurrent deletion-vs-checkout test (deferred from 1B); `OP01_SELLER_RESPONSE` job created; phone masking rules; rate limit 10/min per customer.
- **Prompt:** STANDARD with N=4.

### M5a — Accept/reject/prepare/dispatch + free cancel (HIGH, review)
- **Goal:** `06` §8.1 `accept` (reserves stock, `RESERVE` rows), `reject`, `start-preparing`, `ready-for-pickup`, `dispatch`; §8.3 customer `cancel` Branch A with 1-to-1 stock restore.
- **Acceptance:** lock order 3→4→5→6; accept with insufficient stock → 409 and nothing changes; double accept/cancel is idempotent (no double restore); state-matrix CHECK never violated; real concurrency test: two accepts of orders competing for the last stock → exactly one succeeds (no oversell).
- **Prompt:** STANDARD with N=5a.

### M5b — Handover, COD, failures, remaining cancellations (HIGH, review)
- **Goal:** `handover` (COD payload rules), `failed-handover`, customer `cancel` Branch B, `prep-cancel/respond`, `emergency-cancel`, `confirm-received`.
- **Acceptance:** COD matrix (exact, zero, partial, excess; 422 rules); discrepancy row created; failed-handover restores stock only when `restore_stock=true`; pickup no-show window rule; prep-cancel used once. **After M5b = DEMO SLICE via API.**
- **Prompt:** STANDARD with N=5b.

### M6 — Unavailable items OP-05 (HIGH, review)
- **Goal:** `06` §8.2 mandatory: `unavailable-items`, `unavailable-proposal/respond` (all three `unavailable_pref` branches).
- **Acceptance:** each branch tested incl. late approval with no stock → CANCELLED; stock reversals 1-to-1 with correct `operation_id`.
- **Prompt:** STANDARD with N=6.

### M7 — Worker part 1: timers (HIGH, review)
- **Goal:** `06` §11.1 poller for the timers whose flows exist, exact discovery/execution pattern (unlocked candidates → orders FOR UPDATE → scheduled_jobs FOR UPDATE), retry schedule 10/30/60/120s, `23505` classification, `flock` single-worker guard.
- **Files:** `backend/app/worker/` (`main.py`, `timers.py`), tests with a mocked clock.
- **Acceptance:** OP01 expiry works end to end; crash-recovery test (job stays PENDING); retries and FAILED path tested; no test sleeps in real time.
- **Prompt:** STANDARD with N=7.

### M8 — Worker part 2: outbox, FCM, monitors, reconciliation (HIGH, review)
- **Goal:** `06` §11.2–11.3 (60s monitors with advisory lock, outbox dispatcher, FCM client, invalid-token deactivation) + anonymization reconciliation pass and `python -m app.ops.reconcile_anonymization`.
- **Acceptance:** single sequential dispatcher loop; no duplicate sends across cycles; FCM mocked in tests; reconciliation cursor advances even when one account fails.
- **Prompt:** STANDARD with N=8.

### M9 — Disputes, reviews, notifications feed (HIGH, review)
- **Goal:** `06` §9 all mandatory endpoints (evidence upload URL/signed URL/delete, complaints, COD discrepancy, seller response, review with lock `seller_profiles→orders`, notifications list/read/read-all).
- **Acceptance:** 2h window enforced; `complaint_open` gating of reviews; rating counters correct under concurrent reviews; evidence ownership checks.
- **Prompt:** STANDARD with N=9.

### M10 — Admin APIs (MEDIUM-HIGH; review permission matrix)
- **Goal:** `06` §10 mandatory endpoints + `scripts/seed_super_admin.py`.
- **Acceptance:** every route tested for `operational_admin` vs `super_admin` (403 `FORBIDDEN_ROLE`); every decision writes `admin_audit_logs`; moderation actions limits (restriction 1–14 days; bans super_admin only).
- **Prompt:** STANDARD with N=10.

### M11 — Backend demo + hardening (MEDIUM)
- **Goal:** one script/test that runs the full demo flow; README run instructions; load/concurrency sanity.
- **Acceptance:** `python -m pytest -v tests` all green; demo script prints each step's result.
- **Prompt:** STANDARD with N=11.

## ADMIN WEB (React, in `admin/`)
- **M12:** scaffold (Vite+React+TS), Supabase login, role gating, API client, layout. Acceptance: `npm run build` ok; operational vs super admin menus differ.
- **M13:** verification queue + document viewer (5-min signed URLs), global library suggestions, listing/review moderation.
- **M14:** prep-cancel escalations, complaints, COD discrepancies, failed-handover review.
- **M15:** super-admin: users, platform settings, cities/areas/categories, audit logs.
- Prompt for each: STANDARD with the milestone number. Risk LOW (UI); the permission rules live on the backend.

## FLUTTER (in `mobile/`)
- **M16:** project setup, Supabase auth + session persistence, API client, EN/UR (RTL), mode switcher.
- **M17:** Customer: guest discovery (areas/GPS), shop list, price comparison, cart, checkout (COD), live order tracking.
- **M18:** Seller: onboarding + document upload, opening hours/areas/fees, catalogue + stock, order queue, accept/reject, handover + COD check.
- **M19:** complaints/COD dispute with evidence, reviews, notifications + FCM.
- **M20:** device E2E tests, polish, deployment, final report/docs.
- Acceptance for each: `flutter analyze` clean, `flutter test` green, manual checklist of the screens in the PRD.
