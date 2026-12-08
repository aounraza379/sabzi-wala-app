| path | locks in order | violates rank 1<2<3<4<5<6 yes/no |
|---|---|---|
| `POST /api/v1/orders` (§2.4, §7.1) | `user_profiles (FOR UPDATE)` → `seller_profiles (FOR SHARE)` → `seller_listings (ORDER BY id ASC FOR SHARE)` *(inserts `orders`, `scheduled_jobs`)* | no |
| `POST /api/v1/account/deletion-request` (§2.4, §3.1) | `user_profiles (FOR UPDATE)` → `seller_profiles (FOR UPDATE)` *(updates `orders`, `seller_listings`)* | no |
| `POST /api/v1/seller/orders/{order_id}/accept` (§2.4, §8.1) | `orders (FOR UPDATE)` → `scheduled_jobs (FOR UPDATE)` → `seller_listings (ORDER BY id ASC FOR UPDATE)` *(inserts `stock_movements`)* | no |
| `POST /api/v1/seller/orders/{order_id}/reject` (§8, §8.1) | `orders (FOR UPDATE)` → `scheduled_jobs (FOR UPDATE)` | no |
| `POST /api/v1/seller/orders/{order_id}/start-preparing` (§8, §8.1) | `orders (FOR UPDATE)` → `scheduled_jobs (FOR UPDATE, cancel superseded)` | no |
| `POST /api/v1/seller/orders/{order_id}/ready-for-pickup` (§8, §8.1) | `orders (FOR UPDATE)` → `scheduled_jobs (FOR UPDATE, cancel superseded)` | no |
| `POST /api/v1/seller/orders/{order_id}/dispatch` (§8, §8.1) | `orders (FOR UPDATE)` → `scheduled_jobs (FOR UPDATE, cancel/upsert OP07)` | no |
| `POST /api/v1/seller/orders/{order_id}/revised-eta` (§8, §8.1) | `orders (FOR UPDATE)` → `scheduled_jobs (FOR UPDATE, upsert OP07)` | no |
| `POST /api/v1/seller/orders/{order_id}/handover` (§8, §8.1) | `orders (FOR UPDATE)` → `scheduled_jobs (FOR UPDATE, cancel OP04/OP07)` | no |
| `POST /api/v1/seller/orders/{order_id}/failed-handover` (§8, §8.1, §2.4) | `orders (FOR UPDATE)` → `scheduled_jobs (FOR UPDATE)` *(§8.1 omits explicit `seller_listings ORDER BY id ASC FOR UPDATE` wording when `restore_stock=true`; covered by §2.4 `3→4→5→6`)* | no |
| `POST /api/v1/seller/orders/{order_id}/unavailable-items` (§8, §8.2) | `orders (FOR UPDATE)` → `scheduled_jobs (FOR UPDATE)` → `seller_listings (ORDER BY id ASC FOR UPDATE)` → `stock_movements (trigger)` | no |
| `POST /api/v1/orders/{order_id}/unavailable-proposal/respond` (§8, §8.2) | `orders (FOR UPDATE)` → `scheduled_jobs (FOR UPDATE)` → `seller_listings (ORDER BY id ASC FOR UPDATE)` → `stock_movements (trigger)` | no |
| `POST /api/v1/orders/{order_id}/modifications` (§8, §8.2) | `orders (FOR UPDATE)` → `scheduled_jobs (FOR UPDATE, cancel superseded)` | no |
| `POST /api/v1/seller/orders/{order_id}/modifications/{proposal_id}/respond` (§8, §8.2) | `orders (FOR UPDATE)` → `scheduled_jobs (FOR UPDATE)` → `seller_listings (ORDER BY id ASC FOR UPDATE)` → `stock_movements (trigger)` | no |
| `POST /api/v1/orders/{order_id}/cancel` (§2.4, §8, §8.3) | `orders (FOR UPDATE)` → `scheduled_jobs (FOR UPDATE)` → `seller_listings (ORDER BY id ASC FOR UPDATE)` → `stock_movements (trigger)` | no |
| `POST /api/v1/seller/orders/{order_id}/prep-cancel/respond` (§8, §8.3) | `orders (FOR UPDATE)` → `scheduled_jobs (FOR UPDATE)` → `seller_listings (ORDER BY id ASC FOR UPDATE)` → `stock_movements (trigger)` | no |
| `POST /api/v1/seller/orders/{order_id}/emergency-cancel` (§2.4, §8, §8.3) | `orders (FOR UPDATE)` → `scheduled_jobs (FOR UPDATE)` → `seller_listings (ORDER BY id ASC FOR UPDATE)` → `stock_movements (trigger)` | no |
| `POST /api/v1/orders/{order_id}/dispatch-intercept` (§8, §8.3) | `orders (FOR UPDATE)` → `scheduled_jobs (FOR UPDATE, cancel superseded / insert OP04)` | no |
| `POST /api/v1/seller/orders/{order_id}/dispatch-intercept/respond` (§2.4, §8, §8.3) | `orders (FOR UPDATE)` → `scheduled_jobs (FOR UPDATE)` → `seller_listings (ORDER BY id ASC FOR UPDATE)` → `stock_movements (trigger)` | no |
| `POST /api/v1/orders/{order_id}/confirm-received` (§8, §8.3) | `orders (FOR UPDATE)` → `scheduled_jobs (FOR UPDATE, cancel superseded if any)` | no |
| `POST /api/v1/orders/{order_id}/review` (§2.4, §9.1) | Unlocked `orders` read → `seller_profiles (FOR UPDATE)` → `orders (FOR UPDATE)` | no |
| `POST /api/v1/admin/orders/{order_id}/prep-cancel/resolve` (§2.4, §10) | `orders (FOR UPDATE)` → `scheduled_jobs (FOR UPDATE)` → `seller_listings (ORDER BY id ASC FOR UPDATE)` → `stock_movements (trigger)` | no |
| `POST /api/v1/admin/failed-handovers/{order_id}/verify` (§10) | Touches `orders` (`failed_handover_admin_status`) and `user_profiles` (`failed_handover_review_needed`); **no lock order stated** | yes (unstated; risks `3→1`) |
| `POST /api/v1/admin/moderation/actions` (§10) | Touches `user_profiles` and `seller_profiles`; **no lock order stated** | yes (unstated; risks `2→1`) |
| `Timer Worker Tx 0 → Tx 1` (§2.4, §11.1) | Unlocked `scheduled_jobs` (`Tx 0`) → `orders (FOR UPDATE)` → `scheduled_jobs (FOR UPDATE)` → `seller_listings (ORDER BY id ASC FOR UPDATE)` → `stock_movements (trigger)` | no |
| `Timer Worker 23505 Classification Tx` (§11.1) | Post-rollback `orders (FOR UPDATE)` → `scheduled_jobs (FOR UPDATE)` | no |
