# BUILD_CHEATSHEET.md — Sabzi Wala Quick Reference (`05` v1.7 & `06` v1.5)

## 1. 37 Database Tables (`05` §4)
1. `user_profiles` 2. `user_roles` 3. `cities` 4. `faisalabad_areas` 5. `user_addresses` 6. `user_device_tokens` 7. `user_security_events` 8. `platform_settings` 9. `seller_profiles` 10. `seller_verification_requests` 11. `seller_verification_documents` 12. `seller_opening_hours` 13. `seller_service_areas` 14. `marketplace_categories` 15. `seller_categories` 16. `global_products` 17. `global_product_versions` 18. `global_product_suggestions` 19. `seller_listings` 20. `carts` 21. `cart_items` 22. `orders` 23. `order_item_snapshots` 24. `stock_movements` 25. `order_change_proposals` 26. `order_change_proposal_items` 27. `order_status_history` 28. `order_complaints` 29. `cod_discrepancies` 30. `dispute_evidence_files` 31. `reviews` 32. `moderation_actions` 33. `order_monitor_states` 34. `scheduled_jobs` 35. `notifications` 36. `notification_outbox` 37. `admin_audit_logs`

## 2. 16 Order States (`05` §3)
`PLACED`, `AWAITING_CUSTOMER_ITEM_APPROVAL`, `ACCEPTED`, `MODIFICATION_REQUESTED`, `PREPARING`, `PREP_CANCEL_REQUESTED`, `ADMIN_ESCALATED`, `READY_FOR_PICKUP`, `OUT_FOR_DELIVERY`, `DISPATCH_INTERCEPT_REQUESTED`, `DELIVERED_PENDING_CONFIRM`, `COMPLETED`, `REJECTED`, `EXPIRED_NO_RESPONSE`, `CANCELLED`, `FAILED_HANDOVER`

## 3. API Endpoints & Tiers (`06` §3–§10)
- **§3 Auth, Profile, Addresses, Device Tokens, Deletion (`FYP Mandatory`):**
  `GET /api/v1/auth/me`, `PATCH /api/v1/account/profile`, `POST /api/v1/account/device-tokens`, `DELETE /api/v1/account/device-tokens/{token_id}`, `GET /api/v1/account/security-events`, `POST /api/v1/account/security-events/password-changed`, `GET /api/v1/account/addresses`, `POST /api/v1/account/addresses`, `PATCH /api/v1/account/addresses/{address_id}`, `DELETE /api/v1/account/addresses/{address_id}`, `POST /api/v1/account/deletion-request`
- **§4 Geography, Guest Discovery, Ranking, Price Comparison:**
  - `FYP Mandatory`: `GET /api/v1/cities`, `GET /api/v1/cities/{city_id}/areas`, `POST /api/v1/locations/snap`, `GET /api/v1/discovery/shops`, `GET /api/v1/discovery/shops/{seller_id}`, `GET /api/v1/discovery/shops/{seller_id}/listings`, `GET /api/v1/discovery/search`, `GET /api/v1/discovery/global-products/{global_product_id}/compare`, `GET /api/v1/discovery/shops/{seller_id}/reviews`
  - `Phase 2 Seam`: `GET /api/v1/sellers/{seller_id}/voice-catalogue`
- **§5 Seller Onboarding, Verification, Profile, Catalogue (`FYP Mandatory`):**
  `POST /api/v1/seller/onboarding/upload-url`, `POST /api/v1/seller/onboarding`, `POST /api/v1/seller/verification/additional`, `GET /api/v1/seller/profile`, `PATCH /api/v1/seller/profile`, `PATCH /api/v1/seller/availability`, `PUT /api/v1/seller/opening-hours`, `PUT /api/v1/seller/service-areas`, `GET /api/v1/seller/global-products`, `GET /api/v1/seller/categories`, `POST /api/v1/seller/categories`, `PATCH /api/v1/seller/categories/{category_id}`, `DELETE /api/v1/seller/categories/{category_id}`, `GET /api/v1/seller/listings`, `POST /api/v1/seller/listings`, `PATCH /api/v1/seller/listings/{listing_id}`, `DELETE /api/v1/seller/listings/{listing_id}`, `POST /api/v1/seller/listings/{listing_id}/acknowledge-global-version`, `POST /api/v1/seller/global-product-suggestions`
- **§6 Customer Cart & Checkout Slots:**
  - `FYP Mandatory`: `GET /api/v1/cart`, `PUT /api/v1/cart/items`, `DELETE /api/v1/cart/items/{listing_id}`, `DELETE /api/v1/cart`, `POST /api/v1/cart/merge`
  - `FYP Stretch`: `GET /api/v1/sellers/{seller_id}/delivery-slots`
- **§7 Order Placement & Views (`FYP Mandatory`):**
  `POST /api/v1/orders`, `GET /api/v1/orders`, `GET /api/v1/orders/{order_id}`, `GET /api/v1/seller/orders`, `GET /api/v1/seller/orders/{order_id}`
- **§8 Order Lifecycle, Fulfilment, Stock, Cancellations:**
  - `FYP Mandatory`: `POST /api/v1/seller/orders/{order_id}/accept`, `POST /api/v1/seller/orders/{order_id}/reject`, `POST /api/v1/seller/orders/{order_id}/start-preparing`, `POST /api/v1/seller/orders/{order_id}/ready-for-pickup`, `POST /api/v1/seller/orders/{order_id}/dispatch`, `POST /api/v1/seller/orders/{order_id}/handover`, `POST /api/v1/seller/orders/{order_id}/failed-handover`, `POST /api/v1/seller/orders/{order_id}/unavailable-items`, `POST /api/v1/orders/{order_id}/unavailable-proposal/respond`, `POST /api/v1/orders/{order_id}/cancel`, `POST /api/v1/seller/orders/{order_id}/prep-cancel/respond`, `POST /api/v1/seller/orders/{order_id}/emergency-cancel`, `POST /api/v1/orders/{order_id}/confirm-received`
  - `FYP Stretch`: `POST /api/v1/seller/orders/{order_id}/revised-eta`, `POST /api/v1/orders/{order_id}/modifications`, `POST /api/v1/seller/orders/{order_id}/modifications/{proposal_id}/respond`, `POST /api/v1/orders/{order_id}/dispatch-intercept`, `POST /api/v1/seller/orders/{order_id}/dispatch-intercept/respond`
- **§9 Disputes, Evidence, Verified Reviews, Notifications (`FYP Mandatory`):**
  `POST /api/v1/disputes/evidence/upload-url`, `POST /api/v1/orders/{order_id}/complaints`, `POST /api/v1/orders/{order_id}/cod-discrepancy`, `POST /api/v1/orders/{order_id}/cod-discrepancy/customer-note`, `POST /api/v1/complaints/{complaint_id}/seller-response`, `GET /api/v1/disputes/evidence/{evidence_id}/signed-url`, `DELETE /api/v1/disputes/evidence/{evidence_id}`, `POST /api/v1/orders/{order_id}/review`, `GET /api/v1/notifications`, `PATCH /api/v1/notifications/{notification_id}/read`, `POST /api/v1/notifications/read-all`
- **§10 Admin Web Dashboard APIs:**
  - `FYP Mandatory`: `GET /api/v1/admin/sellers/verification-queue`, `GET /api/v1/admin/sellers/verification-requests/{request_id}`, `POST /api/v1/admin/sellers/verification-requests/{request_id}/decision`, `GET /api/v1/admin/orders/escalations`, `POST /api/v1/admin/orders/{order_id}/prep-cancel/resolve`, `GET /api/v1/admin/complaints`, `POST /api/v1/admin/complaints/{complaint_id}/resolve`, `GET /api/v1/admin/cod-discrepancies`, `POST /api/v1/admin/cod-discrepancies/{discrepancy_id}/resolve`, `GET /api/v1/admin/failed-handovers/pending`, `POST /api/v1/admin/failed-handovers/{order_id}/verify`, `POST /api/v1/admin/moderation/actions`, `POST /api/v1/admin/listings/{listing_id}/moderate`, `POST /api/v1/admin/reviews/{review_id}/moderate`, `GET /api/v1/admin/global-product-suggestions`, `POST /api/v1/admin/global-product-suggestions/{id}/decision`, `POST /api/v1/admin/global-products`, `PATCH /api/v1/admin/global-products/{id}`, `GET/POST/DELETE /api/v1/admin/users`, `GET/PATCH /api/v1/admin/platform-settings`, `POST/PATCH /api/v1/admin/cities`, `/areas`, `/marketplace-categories`, `GET /api/v1/admin/audit-logs`
  - `FYP Stretch`: `GET /api/v1/admin/orders/monitoring`, `GET /api/v1/admin/customers/op09-review-queue`, `POST /api/v1/admin/global-products/bulk-update`

## 4. Fast Test & Milestone Workflow Rules
- **Intermediate loops (Builder / Reviewer / Auditor fixes):** Run ONLY the current milestone's test file (e.g., `python -m pytest -n 4 --basetemp=E:\pytest_tmp tests/api/test_<milestone>.py`) plus `cd backend; python -c "import app.main"`. Never run the full `tests/api tests/db tests/worker` suite during intermediate fix loops.
- **Final gate (once, after required review gate(s) pass):** Run the full regression suite once in parallel: `python -m pytest -n 4 --basetemp=E:\pytest_tmp tests/api tests/db tests/worker`.
- **Low `C:` disk space & temp cleanup:** Pass `--basetemp=E:\pytest_tmp` to `pytest` whenever `C:` drive free space is low, and clean up `E:\pytest_tmp` after test runs (`if (Test-Path E:\pytest_tmp) { Remove-Item -Recurse -Force E:\pytest_tmp }`).
- **Parallel safety (`-n 4`):** Verified safe for the full suite (`tests/api/conftest.py` uses `new_test_user_id()` / `uuid.uuid4()`, rolled-back transactions, and per-worker in-memory rate limiters; `test_persistence.py` isolates `PERSISTENCE_TEST_USER_ID` to a single test; `tests/db/test_stock_trigger.py` uses fresh UUIDs per test). Keep future tests `-n 4`-safe: always use `uuid.uuid4()` for users/entities/slugs, never reuse `00000000-0000-4000-8000-000000000001`, and never commit mutations to singleton `platform_settings`.
- **Architect plans:** Keep under 60 lines as a file-by-file checklist only (no prose summaries of unchanged files).

## 5. Model Routing & Effort Calibration
- **Model Pool Balance (preserve Gemini weekly quota by prioritizing Claude/GPT pools):**
  - `architect`: Claude / GPT top-tier reasoning model (Medium effort for CRUD/UI/demo; High effort only for DB locking/money/concurrency).
  - `builder` (`builder_write`): Fast coding model in the Claude/GPT pool (e.g., Claude Sonnet / GPT Codex or high-efficiency tier).
  - `reviewer`: Cross-family model different from Builder (e.g., GPT if Builder is Claude, or Claude if Builder is Gemini) for independent defect detection.
  - `auditor` (HIGH-risk only): Top-tier Claude Opus / GPT reasoning model with High effort.
- **Effort Calibration:**
  - **HIGH** + `Reviewer` + `Auditor`: ONLY for milestones touching money/COD settlements, stock locks, auth/RLS, migrations, or background concurrency.
  - **MEDIUM** + `Reviewer` ONLY (skip `Auditor`): read/analytics, frontend UI, demo/hardening, or non-financial CRUD milestones.
  - **LOW**: docs, status updates, and merge housekeeping.
