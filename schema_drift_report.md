| 06 section | name used in 06 | name in 05 (or MISSING) | match yes/no |
|---|---|---|---|
| 2.2, 11.2 | `shop_close_time` | `seller_opening_hours.close_time` | no |
| 2.5 | `orders` response `seller_contact_phone` | `seller_profiles.contact_phone` (`MISSING` on `orders`) | no |
| 3.1 | `GET /auth/me` response `user_id` | `user_profiles.id` | no |
| 3.1 | `GET /auth/me` response `seller_status` | `seller_profiles.verification_status` | no |
| 3.1 | `GET /auth/me` enum value `NONE` | `MISSING` (in `seller_profiles.verification_status`) | no |
| 3.1 | `orders.delivery_address_snapshot = '{"anonymized": true}'` (`TEXT` literal) | `orders.delivery_address_snapshot` (`JSONB`) | no |
| 7.1 | `POST /orders` request `delivery_address_id` | `MISSING` on `orders` (`user_addresses.id` / `orders.delivery_area_id`) | no |
| 7.1 | `POST /orders` request `contact_phone` | `orders.customer_contact_phone` | no |
| 7.1 | `orders.delivery_address_snapshot['address_id']` | `MISSING` (in `orders.delivery_address_snapshot` `{label, street_address, landmark, lat, lng}`) | no |
| 7.1 | `orders.delivery_address_snapshot['area_id']` | `MISSING` (in `orders.delivery_address_snapshot`; `orders.delivery_area_id` exists) | no |
| 7.1 | `seller_listings.unit_value` | `MISSING` | no |
| 7.1 | `seller_listings.normalized_unit` | `seller_listings.normalized_base_unit` | no |
| 8.1 | `POST /handover` request `discrepancy_note` | `cod_discrepancies.description` | no |
| 8.1 | `POST /failed-handover` request `reason` | `orders.failed_handover_reason` | no |
| 8.1 | `POST /failed-handover` request `note` | `orders.failed_handover_evidence_note` | no |
| 8.1 | `POST /failed-handover` request `evidence_image_path` | `orders.failed_handover_image_path` | no |
| 8.2 | `POST /unavailable-items` request `unavailable_items[].listing_id` | `order_change_proposal_items.source_listing_id` | no |
| 8.2 | `order_change_proposals` / `order_change_proposal_items` `promised_eta_at` | `MISSING` on proposal tables (`orders.promised_eta_at` exists) | no |
| 8.3, 11.1 | `prep_cancel_requested_at` | `MISSING` | no |
| 10 | `POST /admin/cod-discrepancies/{discrepancy_id}/resolve` request `notes` | `cod_discrepancies.admin_verdict_notes` | no |
