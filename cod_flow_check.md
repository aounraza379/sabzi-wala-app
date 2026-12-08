# `cod_flow_check.md` — COD Discrepancy Flow Trace (`05` §4 #22, #29 & `06` §8.1, §9, §10)

### (a) Seller handover with `cash_received = false`, then customer tries `POST /api/v1/orders/{order_id}/cod-discrepancy`
1. **Seller `POST /api/v1/seller/orders/{order_id}/handover` (`06` §8.1):**
   - `orders.order_status` = `'DELIVERED_PENDING_CONFIRM'`, `orders.delivery_status` = `'HANDED_OVER'`, **`orders.payment_status` = `'DISCREPANCY_REPORTED'`** (`issue_window_ends_at = NOW() + 2h`).
   - Inserts `cod_discrepancies` row (`reported_by_role = 'seller'`, `expected_cash_pkr = total_cod_due_pkr`, `claimed_cash_pkr = collected_cash_pkr`, `description = discrepancy_note`, **`status = 'DISCREPANCY_REPORTED'`**).
2. **Customer tries `POST /api/v1/orders/{order_id}/cod-discrepancy` (`06` §9):**
   - Blocked by `06` §9 rule (*"when no `cod_discrepancies` exists yet"*) and **`05` #29 `cod_discrepancies.order_id UNIQUE`**.
   - **Resulting state:** `orders.payment_status` = **`'DISCREPANCY_REPORTED'`**, `cod_discrepancies` = existing single seller row (**`status = 'DISCREPANCY_REPORTED'`**).
   - **Constraints / Gaps:** No `05` constraint violated. **Spec gaps:** (1) `06` §2.2 has no dedicated error code for a duplicate `cod_discrepancies` conflict; (2) `06` §9 offers no customer counter-evidence/response endpoint on an already-open seller-filed `cod_discrepancies` row (`UNIQUE (order_id)` allows only 1 row); (3) `06` §8.1 does not state whether `orders.collected_cash_pkr` is populated on handover.

---

### (b) Customer reports on a `COD_COLLECTED` order (`POST /api/v1/orders/{order_id}/cod-discrepancy`)
1. **Precondition:** `orders.order_status IN ('DELIVERED_PENDING_CONFIRM', 'COMPLETED')`, `delivery_status = 'HANDED_OVER'`, `payment_status = 'COD_COLLECTED'`, `NOW() <= issue_window_ends_at`, zero rows in `cod_discrepancies`.
2. **Customer `POST /api/v1/orders/{order_id}/cod-discrepancy` (`06` §9):**
   - **Resulting state:** **`orders.payment_status` = `'DISCREPANCY_REPORTED'`**; inserts 1 **`cod_discrepancies`** row (`reported_by = customer_id`, `reported_by_role = 'customer'`, **`status = 'DISCREPANCY_REPORTED'`**).
   - **Constraints / Gaps:** Matches `05` §3.2 `chk_orders_state_matrix` (`DELIVERED_PENDING_CONFIRM` | `COMPLETED` + `DISCREPANCY_REPORTED` + `HANDED_OVER`) and `05` #29 `CHECK` constraints. **Spec gap:** `06` §9 omits the request body field contract for `claimed_cash_pkr` and `description` (both `NOT NULL` in `05` #29).

---

### (c) Admin resolves (`POST /api/v1/admin/cod-discrepancies/{discrepancy_id}/resolve`)
1. **Precondition:** `cod_discrepancies.status` in `'DISCREPANCY_REPORTED'` | `'UNDER_ADMIN_INVESTIGATION'`; `orders.payment_status` in `'DISCREPANCY_REPORTED'` | `'UNDER_ADMIN_INVESTIGATION'`.
2. **Admin `POST /api/v1/admin/cod-discrepancies/{discrepancy_id}/resolve` (`06` §10):**
   - Body `{ "verdict": "RESOLVED_ADJUSTED|RESOLVED_CONFIRMED", "admin_adjusted_cash_pkr": "...", "notes": "..." }`.
   - **Resulting state:** **`orders.payment_status` = `'RESOLVED_ADJUSTED'` or `'RESOLVED_CONFIRMED'`**, and **`cod_discrepancies.status` = `'RESOLVED_ADJUSTED'` or `'RESOLVED_CONFIRMED'`** (`admin_adjusted_cash_pkr`, `admin_verdict_notes`, `resolved_by`, `resolved_at` populated).
   - **Constraints / Gaps:** Matches `05` §3.2 `chk_orders_state_matrix` and `05` #29 `CHECK` constraints. **Spec gaps:** (1) `06` §10 does not define an endpoint to transition `DISCREPANCY_REPORTED -> UNDER_ADMIN_INVESTIGATION`; (2) neither `05` #29 nor `06` §10 requires `admin_adjusted_cash_pkr IS NOT NULL` when `verdict = 'RESOLVED_ADJUSTED'` or clarifies updating `orders.collected_cash_pkr`.
