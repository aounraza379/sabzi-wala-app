# 05_DATABASE_ERD.md — Sabzi Wala Database Design, ERD & Schema Specification

**Document Version:** 1.7 (Added `orders.prep_cancel_requested_at`, `order_change_proposals.promised_eta_at`, and full `delivery_address_snapshot` key list)  
**Status:** `APPROVED`  
`Design Complete — Runtime Integration Tests Pending Migration Execution` *(the 6-part `sabziwala_api_role` integration test suite in Sec 4 #24 remains `EXECUTION PENDING` until executed against live PostgreSQL 15/16+ / Supabase)*  
**Engine & Hosting Target:** PostgreSQL 15+ on Supabase (connected via Supavisor transaction pooler `:6543` using SQLAlchemy Async + `asyncpg` under `sabziwala_api_role`)  
**Grounded In (`APPROVED`):**
- `docs/04_TECHNICAL_ARCHITECTURE.md` (`v2.8` Baseline)
- `docs/03_PRD_AND_MVP.md` (`v1.2` Synced)
- `docs/02_USER_JOURNEYS_AND_ORDER_LIFECYCLE.md` (Synced)
- `docs/00_EXECUTIVE_BRIEF.md` (Synced)

---

## 1. Purpose & Engineering Design Philosophy

This document defines the complete relational database schema, Entity-Relationship Diagrams (ERDs), constraints, indexes, privilege/RLS boundaries, PII retention/anonymization rules, and architectural trade-offs for **Sabzi Wala**.

Rather than dumping generic CRUD tables, every schema decision below is derived directly from the concurrency invariants, security boundaries, state machines, and FYP solo-developer constraints locked in `02`, `03`, and `04`:

### 1.1 Key Database Engineering Decisions & Trade-Offs (Why It Is Designed This Way)

| # | Design Choice | Alternatives Considered | Why We Chose This Design | Traceability |
|---|---|---|---|---|
| **1** | **Relational Normalization (3NF) + Intentional Snapshots & Append-Only Ledgers** | (a) Normalized FKs everywhere (old receipts join live `seller_listings`), OR (b) NoSQL/JSONB order blobs | Pure 3NF breaks historical receipts whenever a seller edits prices or soft-deletes items (`D-05`, `D-23`); pure JSONB loses SQL queryability, FK integrity, and atomic stock updates. Therefore: live entities use strict 3NF, while `order_item_snapshots`, `global_product_versions`, `stock_movements`, `order_status_history`, and `admin_audit_logs` capture immutable history. | `D-05`, `D-23`, `PTS-08`, `PTS-10` |
| **2** | **`TEXT` + Named `CHECK` Constraints instead of PostgreSQL `CREATE TYPE ... AS ENUM`** | Native PostgreSQL `ENUM` types | In Supabase + Alembic migrations, PostgreSQL `ENUM` types cannot remove/rename values easily and `ALTER TYPE ... ADD VALUE` has transactional restrictions. `TEXT` + explicit `CONSTRAINT chk_* CHECK (col IN (...))` gives identical database-level validation, clean diffs in migrations, and painless Phase 2 evolution (e.g., new cancellation codes or categories) with zero table rewrites. | `D-30`, `OP-08` |
| **3** | **End-to-End Composite Foreign Keys for Ownership & Cross-Reference Integrity** | Single-column FKs relying on FastAPI checks | Single-column FKs allow mismatched rows if a bug or migration mislinks IDs (e.g., Seller A's listing inside Seller B's category, a snapshot from Order A attached to a movement in Order B, or a review claiming the wrong seller). Composite FKs enforce ownership at storage level: `(id, seller_id)` across `seller_categories`, `seller_listings`, `seller_verification_requests`, `carts`, `orders`, `order_item_snapshots`, `order_change_proposals`, and `stock_movements`; `(id, order_id, listing_id, seller_id)` linking `stock_movements` → `order_item_snapshots` and self-reversals; `(id, customer_id, seller_id)` on `orders` → `order_complaints`/`reviews`; and `(id, city_id)` on `faisalabad_areas`. | `D-07`, `D-08`, `D-09`, `PTS-08` |
| **4** | **Database-Level `16 × 7 × 7` Allowed State Matrix `CHECK` on `orders`** | Enforcing state combinations only in Python services | A bug in a single background timer or endpoint could silently create corrupt combinations (e.g., `COMPLETED` with `NOT_STARTED`, or `CANCELLED` with `COD_COLLECTED`). One explicit multi-column `CHECK` constraint on `orders (order_status, payment_status, delivery_status, fulfilment_type)` guarantees all 5 `02` invariants at storage level. | `OP-08`, `02` Sec 7 |
| **5** | **Column-Restricted `UPDATE` Grants on `order_item_snapshots`, `notifications`, & `moderation_actions`** | Broad table-wide `UPDATE` grant or splitting tables prematurely | `04` Sec 4.1 lists `order_item_snapshots` as insert-only, while `04` Sec 4.3 updates the single `UNIQUE (order_id, listing_id)` snapshot row during `OP-05` removals and `D-20` edits. Granting `SELECT, INSERT` plus **column-level `UPDATE`** (`active_quantity, active_line_total_pkr, line_status, updated_at` on `order_item_snapshots`; `is_read, read_at` on `notifications`; `is_active, lifted_by, lifted_at` on `moderation_actions`) physically prevents rewriting frozen prices, notification copy/ownership, or enforcement history. | `04` Sec 4.1/4.3/4.5, `OP-05`, `D-20` |
| **6** | **Partial Unique & Partial Queue Indexes Instead of Composite Over-Indexing** | Full-table unique constraints or full B-tree indexes | Full `UNIQUE (order_id, listing_id, movement_type)` blocks multiple `RESERVE_ADJUST`/`RESTORE_ADJUST` operations; full `UNIQUE (order_id, job_type)` blocks re-scheduling after execution. Partial unique indexes (`WHERE movement_type IN ('RESERVE','RESTORE')`, `WHERE status = 'PENDING'`) enforce invariants only on active/initial rows while keeping `next_retry_at WHERE status = 'PENDING'` tiny in RAM for 2–10s worker polling. | `04` Sec 4.3/4.5/4.6 |
| **7** | **Generated `normalized_unit_price_pkr` Column + Cached Rating Counters vs. Time-Windowed Reliability** | Recomputing unit normalization everywhere in Dart/Python, or caching `ReliabilityScore` as a static column | `normalized_unit_price_pkr` (`GENERATED ALWAYS AS ... STORED`) on `seller_listings` eliminates drift across search/comparison queries. `rating_count` & `rating_sum` cache monotonically on `seller_profiles`, whereas `ReliabilityScore` is a rolling **30-day** sliding window that decays automatically with time—so it MUST be queried from time-indexed `orders` + `order_status_history`, not stored as a stale counter. | `PBD-04`, `04` Sec 5 |
| **8** | **Explicit `dispute_evidence_files` Dual-FK (`num_nonnulls = 1`) Over Polymorphic `(entity_type, entity_id)`** | Generic `(parent_type, parent_id UUID)` with no FK | Polymorphic IDs forfeit PostgreSQL referential integrity and cascade/restrict guarantees. Having nullable `complaint_id` and `cod_discrepancy_id` with `CHECK (num_nonnulls(complaint_id, cod_discrepancy_id) = 1)` enforces real foreign keys on both dispute types cleanly. | `D-14`, `D-18`, `D-26` |

---

## 2. Visual Entity-Relationship Diagrams (4 Focused Clusters)

To avoid unreadable spiderwebs, the 37-table schema is divided into **4 domain-aligned ERDs** matching the four sections of the data dictionary.

### ERD-1: Identity, RBAC, Geography & Platform Configuration (`8 Tables`)

```mermaid
erDiagram
    user_profiles ||--o{ user_roles : "has active/revoked roles"
    user_profiles ||--o{ user_addresses : "saves delivery addresses"
    user_profiles ||--o{ user_device_tokens : "registers FCM tokens"
    user_profiles ||--o{ user_security_events : "logs security audit"
    cities ||--o{ faisalabad_areas : "contains neighborhoods"
    cities ||--o{ user_addresses : "scopes city"
    faisalabad_areas ||--o{ user_addresses : "snaps to area"
    user_profiles ||--o{ platform_settings : "super_admin updates"

    user_profiles {
        uuid id PK "Maps 1:1 to auth.users.id"
        text full_name "Scrubbed on account deletion"
        text email "Synced/display; scrubbed on deletion"
        text contact_phone
        text preferred_language "en | ur"
        boolean is_restricted
        timestamptz restriction_until
        boolean is_banned
        timestamptz deleted_at
        timestamptz anonymized_at
    }
    user_roles {
        uuid id PK
        uuid user_id FK
        text role "customer|seller|operational_admin|super_admin"
        uuid granted_by FK
        timestamptz revoked_at "Partial unique WHERE NULL"
    }
    cities {
        uuid id PK
        text slug UK
        text name_en
        text name_ur
        text timezone "Asia/Karachi"
        boolean is_active
    }
    faisalabad_areas {
        uuid id PK
        uuid city_id FK
        text name_en
        text name_ur
        double centroid_lat
        double centroid_lng
        boolean is_active
    }
    user_addresses {
        uuid id PK
        uuid user_id FK
        uuid city_id FK "Composite FK (area_id, city_id)"
        uuid area_id FK
        text label
        text street_address
        double lat "Nullable; scrubbed on anonymization"
        double lng "Nullable; scrubbed on anonymization"
        boolean is_default
        timestamptz deleted_at
        timestamptz anonymized_at
    }
    user_device_tokens {
        uuid id PK
        uuid user_id FK
        text token UK
        text platform "android|ios|web"
        boolean is_active
    }
    user_security_events {
        uuid id PK
        uuid user_id FK
        text event_type
        jsonb metadata_json
        timestamptz created_at
    }
    platform_settings {
        text singleton_key PK "CHECK = 'default'"
        numeric gps_snap_threshold_km "Default 3.0"
        numeric pickup_default_radius_km "Default 10.0"
        numeric weight_distance "Default 0.40"
        numeric weight_rating "Default 0.35"
        numeric weight_reliability "Default 0.25"
        int default_commission_rate_bps "Default 0"
        numeric default_platform_fee_pkr "Default 0"
        uuid updated_by FK
    }
```

### ERD-2: Sellers, Verification, Availability, Catalogue & Inventory (`11 Tables`)

```mermaid
erDiagram
    user_profiles ||--o| seller_profiles : "activates 0..1 shop"
    cities ||--o{ seller_profiles : "locates shop"
    faisalabad_areas ||--o{ seller_profiles : "shop area"
    seller_profiles ||--o{ seller_verification_requests : "submits Basic/Additional"
    seller_verification_requests ||--o{ seller_verification_documents : "attaches private files"
    seller_profiles ||--o{ seller_opening_hours : "weekly schedule"
    seller_profiles ||--o{ seller_service_areas : "covers delivery areas"
    faisalabad_areas ||--o{ seller_service_areas : "covered by sellers"
    seller_profiles ||--o{ seller_categories : "defines shop sections"
    marketplace_categories ||--o{ marketplace_categories : "optional hierarchy"
    marketplace_categories ||--o{ global_products : "categorizes"
    global_products ||--o{ global_product_versions : "immutable version log"
    seller_profiles ||--o{ global_product_suggestions : "suggests global items"
    seller_profiles ||--o{ seller_listings : "lists products"
    seller_categories ||--o{ seller_listings : "groups in shop"
    marketplace_categories ||--o{ seller_listings : "optional browse tag"
    global_products ||--o{ seller_listings : "optional anchor"

    seller_profiles {
        uuid id PK
        uuid user_id FK,UK "Composite UK (id, user_id)"
        uuid city_id FK
        uuid area_id FK "Composite FK (area_id, city_id)"
        text shop_name_en
        text shop_name_ur
        text owner_full_name "Nullable; scrubbed on anonymization"
        text contact_phone "Nullable; scrubbed on anonymization"
        text shop_address "Nullable; scrubbed on anonymization"
        double lat "Nullable; scrubbed on anonymization"
        double lng "Nullable; scrubbed on anonymization"
        text verification_status
        boolean is_manually_open
        timestamptz temp_closed_until
        date vacation_start_date
        date vacation_end_date
        boolean pickup_enabled
        boolean delivery_enabled
        numeric max_delivery_radius_km
        numeric default_delivery_fee_pkr
        numeric min_order_amount_pkr
        int rating_count
        int rating_sum
        timestamptz deleted_at
        timestamptz anonymized_at
    }
    seller_verification_requests {
        uuid id PK "Composite UK (id, seller_id)"
        uuid seller_id FK
        text verification_tier "BASIC | ADDITIONAL"
        text status "PENDING|APPROVED|REJECTED|SUPERSEDED"
        uuid reviewed_by FK
    }
    seller_verification_documents {
        uuid id PK
        uuid verification_request_id FK "Composite FK (req_id, seller_id)"
        uuid seller_id FK
        text doc_type "CNIC_FRONT|CNIC_BACK|SHOPFRONT|UTILITY_BILL"
        text storage_path "Private verification-docs bucket"
    }
    seller_opening_hours {
        uuid id PK
        uuid seller_id FK
        smallint day_of_week "0=Mon .. 6=Sun"
        time open_time
        time close_time
    }
    seller_service_areas {
        uuid seller_id PK,FK
        uuid area_id PK,FK
        numeric delivery_fee_override_pkr
    }
    marketplace_categories {
        uuid id PK
        uuid parent_id FK
        text slug UK
        text name_en
        text name_ur
        boolean is_active
    }
    seller_categories {
        uuid id PK "Composite UK (id, seller_id)"
        uuid seller_id FK
        text name_en
        text name_ur
        timestamptz deleted_at
    }
    global_products {
        uuid id PK
        uuid marketplace_category_id FK
        text canonical_name_en
        text canonical_name_ur
        text roman_urdu_aliases
        text default_unit_type
        int current_version
        boolean is_active
    }
    global_product_versions {
        uuid id PK
        uuid global_product_id FK
        int version_number
        text canonical_name_en
        text canonical_name_ur
        text reference_image_path
        uuid published_by FK
    }
    global_product_suggestions {
        uuid id PK
        uuid seller_id FK
        uuid source_listing_id FK "Composite FK (listing_id, seller_id)"
        text suggested_name_en
        text suggested_name_ur
        text status "PENDING|APPROVED|REJECTED"
        uuid approved_global_product_id FK
    }
    seller_listings {
        uuid id PK "Composite UK (id, seller_id)"
        uuid seller_id FK
        uuid global_product_id FK
        int acknowledged_global_version
        uuid seller_category_id FK "Composite FK (cat_id, seller_id)"
        uuid marketplace_category_id FK
        text title_en
        text title_ur
        numeric price_pkr "CHECK > 0"
        text unit_type
        text custom_unit_label
        text stock_mode "NUMERICAL | TOGGLE"
        numeric stock_qty "NULL for TOGGLE"
        boolean seller_is_available
        text moderation_status
        timestamptz deleted_at
    }
```

### ERD-3: Cart, Orders, Snapshots, Stock Ledger & Proposals (`8 Tables`)

```mermaid
erDiagram
    user_profiles ||--o| carts : "holds at most 1 active cart"
    seller_profiles ||--o{ carts : "1 seller per cart"
    carts ||--o{ cart_items : "contains items (FK cart_id, seller_id)"
    seller_listings ||--o{ cart_items : "references (FK listing_id, seller_id)"
    user_profiles ||--o{ orders : "places orders"
    seller_profiles ||--o{ orders : "receives orders"
    orders ||--o{ order_item_snapshots : "freezes 1 row per (order, listing)"
    seller_listings ||--o{ order_item_snapshots : "ON DELETE RESTRICT"
    orders ||--o{ stock_movements : "records deltas"
    order_item_snapshots ||--o{ stock_movements : "links original line"
    stock_movements ||--o| stock_movements : "1-to-1 reversed_movement_id"
    orders ||--o{ order_change_proposals : "OP-05 / D-20 proposals"
    order_change_proposals ||--o{ order_change_proposal_items : "details proposed changes"
    orders ||--o{ order_status_history : "append-only audit"

    carts {
        uuid id PK
        uuid customer_id FK,UK "Enforces 1 cart per customer"
        uuid seller_id FK "Composite UK (id, seller_id)"
        text fulfilment_type
    }
    cart_items {
        uuid id PK
        uuid cart_id FK
        uuid seller_id FK "Matches cart & listing seller"
        uuid listing_id FK
        numeric quantity "CHECK > 0"
    }
    orders {
        uuid id PK "UK (id, seller_id) & (id, customer_id, seller_id)"
        text order_number UK
        uuid customer_id FK
        uuid seller_id FK
        text idempotency_key "UK (customer_id, idempotency_key)"
        text order_status "16 states + matrix CHECK"
        text payment_status "7 states + matrix CHECK"
        text delivery_status "7 states + matrix CHECK"
        text fulfilment_type "DELIVERY | PICKUP"
        text schedule_type "IMMEDIATE | SCHEDULED"
        text unavailable_pref
        text pickup_code "Nullable Phase 2 PIN"
        numeric total_cod_due_pkr
        timestamptz stock_reserved_at
        timestamptz stock_restored_at
        boolean complaint_open
    }
    order_item_snapshots {
        uuid id PK "UK (id, order_id, listing_id, seller_id)"
        uuid order_id FK "Composite FK (order_id, seller_id)"
        uuid seller_id FK "Matches order & listing seller"
        uuid listing_id FK "Composite FK (listing_id, seller_id)"
        text snapshot_name_en
        numeric snapshot_unit_price_pkr "Immutable"
        numeric original_quantity "Immutable"
        numeric active_quantity "Column-grant updatable"
        text line_status "ACTIVE|REMOVED_UNAVAILABLE|REMOVED_BY_MODIFICATION"
    }
    stock_movements {
        uuid id PK "UK (id, order_id, listing_id, seller_id)"
        uuid order_id FK "Composite FK (order_id, seller_id)"
        uuid seller_id FK "Matches order, listing & snapshot"
        uuid listing_id FK "Composite FK (listing_id, seller_id)"
        uuid order_item_snapshot_id FK "Composite FK (snap_id, order_id, listing_id, seller_id)"
        text movement_type "RESERVE|RESTORE|RESERVE_ADJUST|RESTORE_ADJUST"
        uuid operation_id "NOT NULL on adjustments"
        numeric quantity_delta "<0 reserve, >0 restore"
        uuid reversed_movement_id FK "Composite FK same order/listing/seller"
    }
    order_change_proposals {
        uuid id PK "UK (id, order_id) & (id, seller_id)"
        uuid order_id FK "Composite FK (order_id, seller_id)"
        uuid seller_id FK
        text proposal_type "UNAVAILABLE_ASK_FIRST|CUSTOMER_MODIFICATION"
        text origin_state "PLACED|ACCEPTED|PREPARING"
        text status "PENDING|APPROVED|REJECTED|EXPIRED|CANCELLED"
        timestamptz expires_at
    }
    order_change_proposal_items {
        uuid id PK
        uuid proposal_id FK "Composite FK (proposal_id, seller_id)"
        uuid seller_id FK "Composite FKs to source/target listings"
        text action "REMOVE|SUBSTITUTE|SET_QTY|ADD"
        uuid source_listing_id FK
        uuid target_listing_id FK
        numeric old_quantity
        numeric new_quantity
    }
    order_status_history {
        uuid id PK
        uuid order_id FK
        text from_order_status
        text to_order_status
        text actor_role
        text reason_code
        timestamptz created_at
    }
```

### ERD-4: Disputes, Reviews, Moderation, Monitors, Jobs, Notifications & Audit (`10 Tables`)

```mermaid
erDiagram
    orders ||--o{ order_complaints : "2h issue window complaints"
    orders ||--o| cod_discrepancies : "0..1 active COD cash dispute"
    order_complaints ||--o{ dispute_evidence_files : "complaint evidence"
    cod_discrepancies ||--o{ dispute_evidence_files : "discrepancy evidence"
    orders ||--o| reviews : "at most 1 verified review"
    user_profiles ||--o{ moderation_actions : "customer/seller enforcement"
    seller_profiles ||--o{ moderation_actions : "optional seller target"
    orders ||--o| order_monitor_states : "60s sweep idempotent flags & pauses"
    orders ||--o{ scheduled_jobs : "8 state-changing timers"
    user_profiles ||--o{ notifications : "in-app EN/UR feed"
    notifications ||--|| notification_outbox : "transactional FCM dispatch"
    user_profiles ||--o{ admin_audit_logs : "admin governance log"

    order_complaints {
        uuid id PK
        uuid order_id FK
        uuid customer_id FK
        text complaint_type "SPOILED_ITEM|WRONG_WEIGHT|MISSING_ITEM|LATE_HANDOVER|OTHER"
        text status "OPEN|UNDER_ADMIN_REVIEW|RESOLVED_DISMISSED|RESOLVED_SELLER_REMEDY|RESOLVED_SELLER_HOLD"
        uuid resolved_by FK
    }
    cod_discrepancies {
        uuid id PK
        uuid order_id FK,UK
        numeric reported_cash_pkr
        numeric expected_cash_pkr
        text status "DISCREPANCY_REPORTED|UNDER_ADMIN_INVESTIGATION|RESOLVED_ADJUSTED|RESOLVED_CONFIRMED"
        uuid resolved_by FK
    }
    dispute_evidence_files {
        uuid id PK
        uuid complaint_id FK "num_nonnulls = 1 CHECK"
        uuid cod_discrepancy_id FK
        uuid uploaded_by FK
        text storage_path "Private dispute-evidence bucket"
    }
    reviews {
        uuid id PK
        uuid order_id FK,UK
        uuid customer_id FK
        uuid seller_id FK
        smallint rating "1..5"
        text moderation_status "PUBLISHED|HIDDEN_BY_ADMIN"
    }
    moderation_actions {
        uuid id PK
        uuid target_user_id FK
        uuid target_seller_id FK
        text trigger_source "OP09_3_FAILED_HANDOVERS|DISPUTE|MANUAL"
        text action_type
        int duration_days "1..14 for TEMP_RESTRICTION"
        timestamptz expires_at
        uuid acted_by FK
    }
    order_monitor_states {
        uuid order_id PK,FK
        timestamptz escalation_paused_at
        int preparing_paused_seconds
        int pickup_paused_seconds
        timestamptz accepted_warned_at
        timestamptz preparing_warned_at
        timestamptz dispatched_warned_at
        timestamptz pickup_noshow_prompted_at
        timestamptz pickup_admin_flagged_at
        timestamptz discrepancy_overdue_flagged_at
    }
    scheduled_jobs {
        uuid id PK
        uuid order_id FK
        text job_type "8 state timers"
        text status "PENDING|EXECUTED|CANCELLED|FAILED"
        timestamptz run_at "Immutable SLA timestamp"
        timestamptz next_retry_at "Polled due time; init = run_at"
        smallint attempts
    }
    notifications {
        uuid id PK
        uuid user_id FK
        text target_role
        uuid order_id FK
        text idempotency_key UK
        text title_en
        text title_ur
        boolean is_read
    }
    notification_outbox {
        uuid id PK
        uuid notification_id FK,UK
        text idempotency_key UK
        text status "PENDING|SENT|FAILED"
        timestamptz next_retry_at
        smallint attempts
    }
    admin_audit_logs {
        uuid id PK
        uuid admin_user_id FK
        text admin_role
        text action_type
        text target_entity_type
        uuid target_entity_id
    }
```

---

## 3. Canonical Domain Value Sets (Check Constraints)

Every constrained `TEXT` column below uses a named `CHECK (col IN (...))` constraint so Alembic migrations stay clean while enforcing exact domain validity.

### 3.1 Core State Machines (`02` Sec 6–7, `OP-08`)
- **`order_status` (16 states):**
  `PLACED`, `AWAITING_CUSTOMER_ITEM_APPROVAL`, `ACCEPTED`, `MODIFICATION_REQUESTED`, `PREPARING`, `PREP_CANCEL_REQUESTED`, `ADMIN_ESCALATED`, `READY_FOR_PICKUP`, `OUT_FOR_DELIVERY`, `DISPATCH_INTERCEPT_REQUESTED`, `DELIVERED_PENDING_CONFIRM`, `COMPLETED`, `REJECTED`, `EXPIRED_NO_RESPONSE`, `CANCELLED`, `FAILED_HANDOVER`
- **`payment_status` (7 states):**
  `COD_PENDING`, `COD_COLLECTED`, `DISCREPANCY_REPORTED`, `UNDER_ADMIN_INVESTIGATION`, `RESOLVED_ADJUSTED`, `RESOLVED_CONFIRMED`, `NOT_APPLICABLE_CANCELLED`
- **`delivery_status` (7 states):**
  `NOT_STARTED`, `AWAITING_PICKUP`, `DISPATCHED_BY_SELLER`, `MISSED_SLOT_REVISED_ETA`, `HANDED_OVER`, `NOT_FULFILLED_CANCELLED`, `FAILED_ATTEMPT`

### 3.2 Mandatory Order State Matrix `CHECK` (`orders`)
This single `CHECK` constraint implements the exact `02` Section 7 table plus `fulfilment_type` sanity rules:

```sql
CONSTRAINT chk_orders_state_matrix CHECK (
  (order_status = 'PLACED' AND payment_status = 'COD_PENDING' AND delivery_status = 'NOT_STARTED')
  OR (order_status IN ('AWAITING_CUSTOMER_ITEM_APPROVAL', 'ACCEPTED', 'MODIFICATION_REQUESTED')
      AND payment_status = 'COD_PENDING'
      AND delivery_status IN ('NOT_STARTED', 'MISSED_SLOT_REVISED_ETA'))
  OR (order_status IN ('PREPARING', 'PREP_CANCEL_REQUESTED', 'ADMIN_ESCALATED')
      AND payment_status = 'COD_PENDING'
      AND (delivery_status IN ('NOT_STARTED', 'MISSED_SLOT_REVISED_ETA')
           OR (delivery_status = 'AWAITING_PICKUP' AND fulfilment_type = 'PICKUP')))
  OR (order_status = 'READY_FOR_PICKUP'
      AND fulfilment_type = 'PICKUP'
      AND payment_status = 'COD_PENDING'
      AND delivery_status = 'AWAITING_PICKUP')
  OR (order_status IN ('OUT_FOR_DELIVERY', 'DISPATCH_INTERCEPT_REQUESTED')
      AND fulfilment_type = 'DELIVERY'
      AND payment_status = 'COD_PENDING'
      AND delivery_status IN ('DISPATCHED_BY_SELLER', 'MISSED_SLOT_REVISED_ETA'))
  OR (order_status IN ('DELIVERED_PENDING_CONFIRM', 'COMPLETED')
      AND payment_status IN ('COD_COLLECTED', 'DISCREPANCY_REPORTED', 'UNDER_ADMIN_INVESTIGATION', 'RESOLVED_ADJUSTED', 'RESOLVED_CONFIRMED')
      AND delivery_status = 'HANDED_OVER')
  OR (order_status IN ('REJECTED', 'EXPIRED_NO_RESPONSE', 'CANCELLED')
      AND payment_status = 'NOT_APPLICABLE_CANCELLED'
      AND delivery_status = 'NOT_FULFILLED_CANCELLED')
  OR (order_status = 'FAILED_HANDOVER'
      AND payment_status = 'NOT_APPLICABLE_CANCELLED'
      AND delivery_status = 'FAILED_ATTEMPT')
)
```

### 3.3 Other Constrained Enums
- **`user_roles.role`:** `customer`, `seller`, `operational_admin`, `super_admin`
- **`seller_profiles.verification_status`:** `PENDING_VERIFICATION`, `ADDITIONAL_VERIFICATION_REQUIRED`, `VERIFIED_ACTIVE`, `REJECTED`, `ON_HOLD`, `SUSPENDED` *(Note: `Auth /me` returns `seller_status = 'NONE'` when no `seller_profiles` row exists.)*
- **`seller_listings.unit_type`:** `kg`, `500g`, `250g`, `100g`, `dozen`, `piece`, `bundle`, `custom`
- **`seller_listings.stock_mode`:** `NUMERICAL`, `TOGGLE`
- **`orders.cancellation_reason_code`:** `CUS_CHANGED_MIND_PRE_PREP`, `CUS_PREP_CANCEL_APPROVED`, `CUS_PREP_CANCEL_TIMEOUT`, `CUS_DISPATCH_INTERCEPTED`, `CUS_REJECTED_UNAVAILABLE_CHANGE`, `CUS_NO_RESPONSE_UNAVAILABLE_TIMEOUT`, `CUS_MISSED_DELIVERY_SLOT`, `SEL_OUT_OF_STOCK`, `SEL_SHOP_CLOSED_UNAVAILABLE`, `SEL_DELIVERY_UNABLE`, `SEL_EMERGENCY_CANCEL`, `SYS_SELLER_RESPONSE_TIMEOUT`, `ADM_DISPUTE_OR_MODERATION_CANCEL`
- **`scheduled_jobs.job_type` (8 timers):** `OP01_SELLER_RESPONSE`, `D20_MODIFICATION_TIMEOUT`, `OP05_UNAVAILABLE_TIMEOUT`, `OP03_PREP_CANCEL_SELLER`, `OP03_PREP_CANCEL_ADMIN`, `OP04_DISPATCH_INTERCEPT`, `OP07_MISSED_SLOT_CHECK`, `OP06_HANDOVER_AUTOCOMPLETE`
- **`orders.failed_handover_reason`:** `CUS_UNREACHABLE`, `CUS_REFUSED_COD`, `CUS_PICKUP_NO_SHOW`, `SEL_FAILED`

---

## 4. Complete Table-by-Table Data Dictionary (`37 Tables`)

> **Global Conventions Across All Tables:**
> - Primary keys default to `gen_random_uuid()` unless noted.
> - All timestamp columns are `TIMESTAMPTZ` stored in **UTC**; UI/business-hours/slot calculations convert using `cities.timezone` (`Asia/Karachi`, `UTC+5`).
> - Every table in `public` has `ENABLE ROW LEVEL SECURITY`, explicit `REVOKE ALL` from `PUBLIC, anon, authenticated`, and an explicit `TO sabziwala_api_role` policy matching its privilege tier (Section 5).

---

### Cluster A: Identity, RBAC, Geography & Platform Configuration (`8 Tables`)

#### 1. `user_profiles`
Mirrors `auth.users(id)` for domain attributes, restriction gates, and PII deletion state.
- **Privilege Tier:** Standard RW (`SELECT, INSERT, UPDATE` — soft-delete/anonymization only, **no `DELETE`**).
- **Columns:**
  - `id UUID PK` *(matches `Supabase Auth` `auth.users.id`; intentionally omits cross-schema FK to `auth.users` so local/CI Postgres test runs don't fail without Supabase's `auth` schema)*
  - `full_name TEXT NULL` *(required at onboarding; scrubbed to `'Deleted User'` on account deletion)*
  - `email TEXT NULL` *(lowercase mirror of auth email for fast Admin search; scrubbed on deletion)*
  - `contact_phone TEXT NULL` *(validated PK format on checkout; scrubbed on deletion)*
  - `preferred_language TEXT NOT NULL DEFAULT 'en' CHECK (preferred_language IN ('en', 'ur'))`
  - `is_restricted BOOLEAN NOT NULL DEFAULT FALSE`
  - `restriction_until TIMESTAMPTZ NULL`
  - `restriction_reason TEXT NULL`
  - `is_banned BOOLEAN NOT NULL DEFAULT FALSE`
  - `ban_reason TEXT NULL`
  - `failed_handover_review_needed BOOLEAN NOT NULL DEFAULT FALSE` *(set when rolling 30d verified failures hit `>= 3`; cleared after Admin `moderation_actions` review)*
  - `deletion_requested_at TIMESTAMPTZ NULL`
  - `deleted_at TIMESTAMPTZ NULL`
  - `anonymized_at TIMESTAMPTZ NULL`
  - `created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`
  - `updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`
- **Key Indexes:** `CREATE UNIQUE INDEX uq_user_profiles_email_active ON user_profiles (LOWER(email)) WHERE email IS NOT NULL AND anonymized_at IS NULL;`

#### 2. `user_roles`
Authoritative RBAC table (never read from user-editable JWT `user_metadata`).
- **Privilege Tier:** Standard RW (`SELECT, INSERT, UPDATE`).
- **Columns:**
  - `id UUID PK DEFAULT gen_random_uuid()`
  - `user_id UUID NOT NULL FK -> user_profiles(id)`
  - `role TEXT NOT NULL CHECK (role IN ('customer', 'seller', 'operational_admin', 'super_admin'))`
  - `granted_by UUID NULL FK -> user_profiles(id)` *(`NULL` for public customer self-signup or initial CLI bootstrap)*
  - `created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`
  - `revoked_at TIMESTAMPTZ NULL`
  - `revoked_by UUID NULL FK -> user_profiles(id)`
- **Key Indexes:** `CREATE UNIQUE INDEX uq_user_roles_active ON user_roles (user_id, role) WHERE revoked_at IS NULL;`

#### 3. `cities`
Enables multi-city rollout (`D-30`) with Faisalabad seeded active.
- **Privilege Tier:** Standard RW (`SELECT, INSERT, UPDATE`; Super-Admin gated in FastAPI).
- **Columns:**
  - `id UUID PK DEFAULT gen_random_uuid()`
  - `slug TEXT NOT NULL UNIQUE` *(`'faisalabad'`)*
  - `name_en TEXT NOT NULL`
  - `name_ur TEXT NOT NULL`
  - `timezone TEXT NOT NULL DEFAULT 'Asia/Karachi'`
  - `center_lat DOUBLE PRECISION NOT NULL`
  - `center_lng DOUBLE PRECISION NOT NULL`
  - `is_active BOOLEAN NOT NULL DEFAULT FALSE`
  - `created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`

#### 4. `faisalabad_areas`
Curated neighborhood zones for Haversine GPS snapping (`<= 3 km`), seller service-area checkboxes, and discovery (`PTS-04`).
- **Privilege Tier:** Standard RW (`SELECT, INSERT, UPDATE`; Super-Admin gated in FastAPI).
- **Columns:**
  - `id UUID PK DEFAULT gen_random_uuid()`
  - `city_id UUID NOT NULL FK -> cities(id)`
  - `name_en TEXT NOT NULL` *(e.g., `'Peoples Colony No. 1'`, `'Madina Town'`, `'D-Ground'`)*
  - `name_ur TEXT NOT NULL`
  - `centroid_lat DOUBLE PRECISION NOT NULL`
  - `centroid_lng DOUBLE PRECISION NOT NULL`
  - `is_active BOOLEAN NOT NULL DEFAULT TRUE`
  - `created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`
- **Key Constraints & Indexes:** `UNIQUE (id, city_id)`, `UNIQUE (city_id, name_en)`, `INDEX ix_faisalabad_areas_city_active ON faisalabad_areas (city_id, is_active)`.

#### 5. `user_addresses`
Customer saved delivery pins and neighborhood selections (`CJ-01`, `CJ-02`).
- **Privilege Tier:** Standard RW (`SELECT, INSERT, UPDATE, DELETE` — scrubbed/deleted on account deletion `PBD-01`).
- **Columns:**
  - `id UUID PK DEFAULT gen_random_uuid()`
  - `user_id UUID NOT NULL FK -> user_profiles(id)`
  - `city_id UUID NOT NULL FK -> cities(id)`
  - `area_id UUID NOT NULL`
  - `label TEXT NOT NULL` *(e.g., `'Home'`, `'Office'`)*
  - `street_address TEXT NOT NULL`
  - `landmark TEXT NULL`
  - `lat DOUBLE PRECISION NULL` *(required while active; nulled on account anonymization)*
  - `lng DOUBLE PRECISION NULL` *(required while active; nulled on account anonymization)*
  - `is_default BOOLEAN NOT NULL DEFAULT FALSE`
  - `deleted_at TIMESTAMPTZ NULL`
  - `anonymized_at TIMESTAMPTZ NULL`
  - `created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`
- **Key Constraints & Indexes:**
  - `FOREIGN KEY (area_id, city_id) REFERENCES faisalabad_areas(id, city_id)` *(prevents linking an address in City A to an area in City B)*
  - `CONSTRAINT chk_user_addresses_pii_active CHECK ((anonymized_at IS NULL AND lat IS NOT NULL AND lng IS NOT NULL) OR (anonymized_at IS NOT NULL AND street_address = '[REDACTED]' AND landmark IS NULL AND lat IS NULL AND lng IS NULL AND is_default = FALSE AND deleted_at IS NOT NULL))`
  - `CREATE UNIQUE INDEX uq_user_addresses_default ON user_addresses (user_id) WHERE is_default = TRUE AND deleted_at IS NULL;`

#### 6. `user_device_tokens`
Stores FCM tokens per device; invalid tokens are deactivated (`is_active = FALSE`) during outbox `Tx B` (`04` Sec 4.5).
- **Privilege Tier:** Standard RW (`SELECT, INSERT, UPDATE, DELETE`).
- **Columns:**
  - `id UUID PK DEFAULT gen_random_uuid()`
  - `user_id UUID NOT NULL FK -> user_profiles(id)`
  - `fcm_token TEXT NOT NULL UNIQUE`
  - `platform TEXT NOT NULL CHECK (platform IN ('android', 'ios', 'web'))`
  - `is_active BOOLEAN NOT NULL DEFAULT TRUE`
  - `last_seen_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`
  - `created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`
- **Key Indexes:** `INDEX ix_user_device_tokens_user_active ON user_device_tokens (user_id) WHERE is_active = TRUE;`

#### 7. `user_security_events` *(Append-Only)*
Powers user account activity history (`CJ-05`, `D-27`, `NFR-002`).
- **Privilege Tier:** Append-Only (`SELECT, INSERT` only — **no `UPDATE`/`DELETE`**).
- **Columns:**
  - `id UUID PK DEFAULT gen_random_uuid()`
  - `user_id UUID NOT NULL FK -> user_profiles(id)`
  - `event_type TEXT NOT NULL CHECK (event_type IN ('LOGIN_SUCCESS', 'PASSWORD_CHANGED', 'SELLER_MODE_ACTIVATED', 'DELETION_REQUESTED', 'ACCOUNT_ANONYMIZED', 'ACCOUNT_RESTRICTED', 'ACCOUNT_BANNED'))`
  - `ip_address TEXT NULL`
  - `user_agent TEXT NULL`
  - `metadata_json JSONB NOT NULL DEFAULT '{}'::jsonb`
  - `created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`
- **Key Indexes:** `INDEX ix_user_security_events_user_created ON user_security_events (user_id, created_at DESC);`

#### 8. `platform_settings`
Singleton operational configuration controlled exclusively by `super_admin` (`D-15`, `PBD-03`, `PBD-18`).
- **Privilege Tier:** Config (`SELECT, UPDATE` only — **no `INSERT`/`DELETE`** after seed migration).
- **Columns:**
  - `singleton_key TEXT PK DEFAULT 'default' CHECK (singleton_key = 'default')`
  - `gps_snap_threshold_km NUMERIC(5,2) NOT NULL DEFAULT 3.00 CHECK (gps_snap_threshold_km > 0)`
  - `pickup_default_radius_km NUMERIC(5,2) NOT NULL DEFAULT 10.00 CHECK (pickup_default_radius_km > 0)`
  - `pickup_city_cap_km NUMERIC(5,2) NOT NULL DEFAULT 25.00 CHECK (pickup_city_cap_km > 0)`
  - `weight_distance NUMERIC(4,3) NOT NULL DEFAULT 0.400`
  - `weight_rating NUMERIC(4,3) NOT NULL DEFAULT 0.350`
  - `weight_reliability NUMERIC(4,3) NOT NULL DEFAULT 0.250`
  - `rating_prior NUMERIC(3,2) NOT NULL DEFAULT 4.00`
  - `rating_smoothing_m INT NOT NULL DEFAULT 5 CHECK (rating_smoothing_m >= 0)`
  - `reliability_prior NUMERIC(4,3) NOT NULL DEFAULT 0.850`
  - `reliability_smoothing_m INT NOT NULL DEFAULT 5 CHECK (reliability_smoothing_m >= 0)`
  - `default_commission_rate_bps INT NOT NULL DEFAULT 0 CHECK (default_commission_rate_bps BETWEEN 0 AND 10000)`
  - `default_platform_fee_pkr NUMERIC(10,2) NOT NULL DEFAULT 0.00 CHECK (default_platform_fee_pkr >= 0)`
  - `updated_by UUID NULL FK -> user_profiles(id)`
  - `updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`
- **Check:** `CHECK (ABS((weight_distance + weight_rating + weight_reliability) - 1.000) <= 0.001)`

---

### Cluster B: Seller Profiles, Verification, Availability & Hybrid Catalogue (`11 Tables`)

#### 9. `seller_profiles`
Shop identity, verification state, availability controls, fees, coordinates, incremental rating totals, and PII-anonymization support (`SJ-01`–`SJ-03`, `PBD-01`).
- **Privilege Tier:** Standard RW (`SELECT, INSERT, UPDATE` — soft-delete/anonymization only; **no `DELETE`**).
- **Columns:**
  - `id UUID PK DEFAULT gen_random_uuid()`
  - `user_id UUID NOT NULL UNIQUE FK -> user_profiles(id)`
  - `city_id UUID NOT NULL FK -> cities(id)`
  - `area_id UUID NOT NULL`
  - `shop_name_en TEXT NOT NULL` *(public storefront name preserved on closed historical receipts after anonymization)*
  - `shop_name_ur TEXT NOT NULL`
  - `owner_full_name TEXT NULL` *(required while active; nulled on seller account anonymization)*
  - `contact_phone TEXT NULL` *(required while active; nulled on seller account anonymization)*
  - `shop_address TEXT NULL` *(required while active; nulled on seller account anonymization)*
  - `lat DOUBLE PRECISION NULL` *(required while active; nulled on seller account anonymization)*
  - `lng DOUBLE PRECISION NULL` *(required while active; nulled on seller account anonymization)*
  - `verification_status TEXT NOT NULL DEFAULT 'PENDING_VERIFICATION' CHECK (verification_status IN ('PENDING_VERIFICATION', 'ADDITIONAL_VERIFICATION_REQUIRED', 'VERIFIED_ACTIVE', 'REJECTED', 'ON_HOLD', 'SUSPENDED'))`
  - `is_manually_open BOOLEAN NOT NULL DEFAULT TRUE`
  - `temp_closed_until TIMESTAMPTZ NULL`
  - `temp_close_reason TEXT NULL`
  - `vacation_start_date DATE NULL`
  - `vacation_end_date DATE NULL`
  - `pickup_enabled BOOLEAN NOT NULL DEFAULT TRUE`
  - `delivery_enabled BOOLEAN NOT NULL DEFAULT TRUE`
  - `max_delivery_radius_km NUMERIC(5,2) NULL CHECK (max_delivery_radius_km IS NULL OR max_delivery_radius_km > 0)`
  - `default_delivery_fee_pkr NUMERIC(10,2) NOT NULL DEFAULT 0.00 CHECK (default_delivery_fee_pkr >= 0)`
  - `min_order_amount_pkr NUMERIC(10,2) NULL CHECK (min_order_amount_pkr IS NULL OR min_order_amount_pkr >= 0)`
  - `rating_count INT NOT NULL DEFAULT 0 CHECK (rating_count >= 0)`
  - `rating_sum INT NOT NULL DEFAULT 0 CHECK (rating_sum >= 0)`
  - `deleted_at TIMESTAMPTZ NULL`
  - `anonymized_at TIMESTAMPTZ NULL`
  - `created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`
  - `updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`
- **Constraints & Indexes:**
  - `UNIQUE (id, user_id)` *(referenced by `moderation_actions` to ensure `target_seller_id` owns `target_user_id`)*
  - `FOREIGN KEY (area_id, city_id) REFERENCES faisalabad_areas(id, city_id)` *(ensures `area_id` belongs to `city_id`)*
  - `CONSTRAINT chk_seller_profiles_pii_active CHECK ((anonymized_at IS NULL AND owner_full_name IS NOT NULL AND contact_phone IS NOT NULL AND shop_address IS NOT NULL AND lat IS NOT NULL AND lng IS NOT NULL) OR (anonymized_at IS NOT NULL AND owner_full_name IS NULL AND contact_phone IS NULL AND shop_address IS NULL AND lat IS NULL AND lng IS NULL AND verification_status = 'SUSPENDED' AND is_manually_open = FALSE AND deleted_at IS NOT NULL))` *(active shops must supply all PII/geo fields; anonymized shops must scrub all 5 PII fields)*
  - `CHECK ((vacation_start_date IS NULL AND vacation_end_date IS NULL) OR (vacation_start_date IS NOT NULL AND vacation_end_date IS NOT NULL AND vacation_end_date >= vacation_start_date))`
  - `CHECK (pickup_enabled = TRUE OR delivery_enabled = TRUE)`
  - `INDEX ix_seller_profiles_discovery ON seller_profiles (city_id, verification_status, deleted_at, lat, lng) WHERE verification_status = 'VERIFIED_ACTIVE' AND deleted_at IS NULL;` *(supports B-tree bounding-box prefilter + Haversine sort `04` Sec 4.8)*

#### 10. `seller_verification_requests`
Tracks initial Basic Verification and any Admin-requested Additional Verification rounds (`D-10`, `PBD-17`).
- **Privilege Tier:** Standard RW (`SELECT, INSERT, UPDATE`).
- **Columns:**
  - `id UUID PK DEFAULT gen_random_uuid()`
  - `seller_id UUID NOT NULL FK -> seller_profiles(id)`
  - `verification_tier TEXT NOT NULL CHECK (verification_tier IN ('BASIC', 'ADDITIONAL'))`
  - `status TEXT NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING', 'APPROVED', 'REJECTED', 'SUPERSEDED'))`
  - `request_reason TEXT NULL` *(populated when Admin requests Additional Verification)*
  - `admin_notes TEXT NULL`
  - `reviewed_by UUID NULL FK -> user_profiles(id)`
  - `reviewed_at TIMESTAMPTZ NULL`
  - `created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`
- **Key Constraints & Indexes:** `UNIQUE (id, seller_id)`, `CREATE UNIQUE INDEX uq_seller_verif_pending ON seller_verification_requests (seller_id) WHERE status = 'PENDING';`

#### 11. `seller_verification_documents`
Private `verification-docs` bucket file metadata (`PTS-06`).
- **Privilege Tier:** Standard RW (`SELECT, INSERT, UPDATE`).
- **Columns:**
  - `id UUID PK DEFAULT gen_random_uuid()`
  - `verification_request_id UUID NOT NULL`
  - `seller_id UUID NOT NULL FK -> seller_profiles(id)`
  - `doc_type TEXT NOT NULL CHECK (doc_type IN ('CNIC_FRONT', 'CNIC_BACK', 'SHOPFRONT_PHOTO', 'UTILITY_BILL', 'OTHER'))`
  - `storage_path TEXT NOT NULL` *(private path; exposed only via 5-min signed URLs)*
  - `mime_type TEXT NOT NULL`
  - `file_size_bytes INT NOT NULL CHECK (file_size_bytes > 0)`
  - `created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`
- **Composite Constraint:** `FOREIGN KEY (verification_request_id, seller_id) REFERENCES seller_verification_requests(id, seller_id)` *(prevents attaching Seller A's document to Seller B's verification request)*.

#### 12. `seller_opening_hours`
Weekly recurring opening windows (`Asia/Karachi` local time, supports split shifts per day).
- **Privilege Tier:** Standard RW (`SELECT, INSERT, UPDATE, DELETE`).
- **Columns:**
  - `id UUID PK DEFAULT gen_random_uuid()`
  - `seller_id UUID NOT NULL FK -> seller_profiles(id)`
  - `day_of_week SMALLINT NOT NULL CHECK (day_of_week BETWEEN 0 AND 6)` *(`0 = Monday ... 6 = Sunday`, matching Python `weekday()`)*
  - `open_time TIME NOT NULL`
  - `close_time TIME NOT NULL`
  - `CHECK (close_time > open_time)`
- **Key Indexes:** `INDEX ix_seller_opening_hours_seller_day ON seller_opening_hours (seller_id, day_of_week, open_time);`

#### 13. `seller_service_areas`
Many-to-many junction linking shops to covered `faisalabad_areas` (`D-12`, `D-16`).
- **Privilege Tier:** Standard RW (`SELECT, INSERT, UPDATE, DELETE`).
- **Columns:**
  - `seller_id UUID NOT NULL FK -> seller_profiles(id)`
  - `area_id UUID NOT NULL FK -> faisalabad_areas(id)`
  - `delivery_fee_override_pkr NUMERIC(10,2) NULL CHECK (delivery_fee_override_pkr IS NULL OR delivery_fee_override_pkr >= 0)`
  - `created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`
  - **PK:** `(seller_id, area_id)`
- **Key Indexes:** `INDEX ix_seller_service_areas_area ON seller_service_areas (area_id, seller_id);`

#### 14. `marketplace_categories`
Admin-curated top-level browse categories (`PBD-04`: Vegetables first, Fruits/Spices/Groceries extensible per `D-30`).
- **Privilege Tier:** Standard RW (`SELECT, INSERT, UPDATE`).
- **Columns:**
  - `id UUID PK DEFAULT gen_random_uuid()`
  - `parent_id UUID NULL FK -> marketplace_categories(id)`
  - `slug TEXT NOT NULL UNIQUE`
  - `name_en TEXT NOT NULL`
  - `name_ur TEXT NOT NULL`
  - `display_order INT NOT NULL DEFAULT 0`
  - `is_active BOOLEAN NOT NULL DEFAULT TRUE`
  - `created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`

#### 15. `seller_categories`
Seller-owned shop sections (`D-06`: sellers organize their own shop categories freely).
- **Privilege Tier:** Standard RW (`SELECT, INSERT, UPDATE`).
- **Columns:**
  - `id UUID PK DEFAULT gen_random_uuid()`
  - `seller_id UUID NOT NULL FK -> seller_profiles(id)`
  - `name_en TEXT NOT NULL`
  - `name_ur TEXT NOT NULL`
  - `display_order INT NOT NULL DEFAULT 0`
  - `is_active BOOLEAN NOT NULL DEFAULT TRUE`
  - `deleted_at TIMESTAMPTZ NULL`
  - `created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`
- **Key Constraints & Indexes:**
  - `UNIQUE (id, seller_id)` *(referenced by `seller_listings` composite FK to guarantee category ownership)*
  - `CREATE UNIQUE INDEX uq_seller_categories_name ON seller_categories (seller_id, LOWER(name_en)) WHERE deleted_at IS NULL;`

#### 16. `global_products`
Preloaded vegetable reference catalogue + cross-seller comparison anchor (`D-06`, `D-23`, `PTS-10`).
- **Privilege Tier:** Standard RW (`SELECT, INSERT, UPDATE`).
- **Columns:**
  - `id UUID PK DEFAULT gen_random_uuid()`
  - `marketplace_category_id UUID NOT NULL FK -> marketplace_categories(id)`
  - `canonical_name_en TEXT NOT NULL`
  - `canonical_name_ur TEXT NOT NULL`
  - `roman_urdu_aliases TEXT NOT NULL DEFAULT ''` *(space/comma-separated e.g. `'aloo batata'` for `pg_trgm` search)*
  - `default_unit_type TEXT NOT NULL CHECK (default_unit_type IN ('kg', '500g', '250g', '100g', 'dozen', 'piece', 'bundle'))`
  - `reference_image_path TEXT NULL`
  - `current_version INT NOT NULL DEFAULT 1 CHECK (current_version >= 1)`
  - `is_active BOOLEAN NOT NULL DEFAULT TRUE`
  - `created_by UUID NULL FK -> user_profiles(id)`
  - `created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`
  - `updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`
- **Key Indexes:** `GIN` trigram index (`gin_trgm_ops`) on `(canonical_name_en || ' ' || canonical_name_ur || ' ' || roman_urdu_aliases)`.

#### 17. `global_product_versions` *(Append-Only)*
Immutable version history enabling non-destructive `"v2 available"` seller sync notices (`D-23`, `PTS-10`).
- **Privilege Tier:** Append-Only (`SELECT, INSERT` only — **no `UPDATE`/`DELETE`** per `04` Sec 4.1).
- **Columns:**
  - `id UUID PK DEFAULT gen_random_uuid()`
  - `global_product_id UUID NOT NULL FK -> global_products(id)`
  - `version_number INT NOT NULL CHECK (version_number >= 1)`
  - `canonical_name_en TEXT NOT NULL`
  - `canonical_name_ur TEXT NOT NULL`
  - `roman_urdu_aliases TEXT NOT NULL DEFAULT ''`
  - `default_unit_type TEXT NOT NULL`
  - `reference_image_path TEXT NULL`
  - `change_summary TEXT NULL`
  - `published_by UUID NULL FK -> user_profiles(id)`
  - `created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`
- **Key Indexes:** `UNIQUE (global_product_id, version_number)`.

#### 18. `global_product_suggestions`
Seller submissions proposing new items for the Global Product Library (`D-22`).
- **Privilege Tier:** Standard RW (`SELECT, INSERT, UPDATE`).
- **Columns:**
  - `id UUID PK DEFAULT gen_random_uuid()`
  - `seller_id UUID NOT NULL FK -> seller_profiles(id)`
  - `source_listing_id UUID NULL`
  - `suggested_marketplace_category_id UUID NOT NULL FK -> marketplace_categories(id)`
  - `suggested_name_en TEXT NOT NULL`
  - `suggested_name_ur TEXT NOT NULL`
  - `suggested_unit_type TEXT NOT NULL CHECK (suggested_unit_type IN ('kg', '500g', '250g', '100g', 'dozen', 'piece', 'bundle', 'custom'))`
  - `notes TEXT NULL`
  - `reference_image_path TEXT NULL`
  - `status TEXT NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING', 'APPROVED', 'REJECTED'))`
  - `approved_global_product_id UUID NULL FK -> global_products(id)`
  - `reviewed_by UUID NULL FK -> user_profiles(id)`
  - `review_notes TEXT NULL`
  - `reviewed_at TIMESTAMPTZ NULL`
  - `created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`
- **Composite Constraint:** `FOREIGN KEY (source_listing_id, seller_id) REFERENCES seller_listings(id, seller_id)` *(PostgreSQL `MATCH SIMPLE`: skipped when `source_listing_id IS NULL`; enforces seller ownership whenever a source listing is linked)*.

#### 19. `seller_listings`
Live shop inventory items implementing the strict 3-concept stock separation (`04` Sec 4.3), soft-delete, normalized price comparison (`PBD-04`), and global version tracking (`D-23`).
- **Privilege Tier:** Standard RW (`SELECT, INSERT, UPDATE` — soft-delete via `deleted_at`; **no `DELETE`**).
- **Columns:**
  - `id UUID PK DEFAULT gen_random_uuid()`
  - `seller_id UUID NOT NULL FK -> seller_profiles(id)`
  - `global_product_id UUID NULL FK -> global_products(id)`
  - `acknowledged_global_version INT NULL`
  - `seller_category_id UUID NOT NULL`
  - `marketplace_category_id UUID NULL FK -> marketplace_categories(id)`
  - `title_en TEXT NOT NULL`
  - `title_ur TEXT NOT NULL`
  - `description_en TEXT NULL`
  - `description_ur TEXT NULL`
  - `image_path TEXT NULL`
  - `price_pkr NUMERIC(10,2) NOT NULL CHECK (price_pkr > 0)`
  - `unit_type TEXT NOT NULL CHECK (unit_type IN ('kg', '500g', '250g', '100g', 'dozen', 'piece', 'bundle', 'custom'))`
  - `custom_unit_label TEXT NULL`
  - `normalized_base_unit TEXT GENERATED ALWAYS AS (CASE WHEN unit_type IN ('kg','500g','250g','100g') THEN 'PER_KG' WHEN unit_type IN ('dozen','piece') THEN 'PER_PIECE' WHEN unit_type = 'bundle' THEN 'PER_BUNDLE' ELSE NULL END) STORED`
  - `normalized_unit_price_pkr NUMERIC(12,4) GENERATED ALWAYS AS (CASE unit_type WHEN 'kg' THEN price_pkr WHEN '500g' THEN price_pkr * 2.0 WHEN '250g' THEN price_pkr * 4.0 WHEN '100g' THEN price_pkr * 10.0 WHEN 'dozen' THEN price_pkr / 12.0 WHEN 'piece' THEN price_pkr WHEN 'bundle' THEN price_pkr ELSE NULL END) STORED`
  - `stock_mode TEXT NOT NULL CHECK (stock_mode IN ('NUMERICAL', 'TOGGLE'))`
  - `stock_qty NUMERIC(10,3) NULL`
  - `seller_is_available BOOLEAN NOT NULL DEFAULT TRUE`
  - `moderation_status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK (moderation_status IN ('ACTIVE', 'HIDDEN_BY_ADMIN', 'DELISTED_BY_ADMIN'))`
  - `moderation_reason TEXT NULL`
  - `moderated_by UUID NULL FK -> user_profiles(id)`
  - `moderated_at TIMESTAMPTZ NULL`
  - `deleted_at TIMESTAMPTZ NULL`
  - `created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`
  - `updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`
- **Mandatory Constraints & Indexes (`04` Sec 4.3, `D-05`):**
  - `UNIQUE (id, seller_id)` *(referenced by `cart_items`, `order_item_snapshots`, `stock_movements`, `order_change_proposal_items`, and `global_product_suggestions` composite FKs)*
  - `FOREIGN KEY (seller_category_id, seller_id) REFERENCES seller_categories(id, seller_id)` *(prevents assigning a listing to another seller's shop category)*
  - `CHECK (stock_qty IS NULL OR stock_qty >= 0)`
  - `CHECK ((stock_mode = 'NUMERICAL' AND stock_qty IS NOT NULL) OR (stock_mode = 'TOGGLE' AND stock_qty IS NULL))`
  - `CHECK ((unit_type = 'custom' AND custom_unit_label IS NOT NULL) OR (unit_type <> 'custom' AND custom_unit_label IS NULL))`
  - `INDEX ix_seller_listings_storefront ON seller_listings (seller_id, seller_category_id) WHERE deleted_at IS NULL AND moderation_status = 'ACTIVE';`
  - `INDEX ix_seller_listings_global_compare ON seller_listings (global_product_id, normalized_base_unit, normalized_unit_price_pkr) WHERE global_product_id IS NOT NULL AND deleted_at IS NULL AND moderation_status = 'ACTIVE' AND seller_is_available = TRUE;`
  - `INDEX ix_seller_listings_search_trgm ON seller_listings USING GIN ((title_en || ' ' || title_ur) gin_trgm_ops) WHERE deleted_at IS NULL AND moderation_status = 'ACTIVE';`

---

### Cluster C: Shopping Cart, Orders, Snapshots, Stock Ledger & Proposals (`8 Tables`)

#### 20. `carts`
Authenticated customer shopping cart (`D-07`: strictly 1 seller per customer cart; guests store locally and call `POST /cart/merge` upon login).
- **Privilege Tier:** Standard RW (`SELECT, INSERT, UPDATE, DELETE`).
- **Columns:**
  - `id UUID PK DEFAULT gen_random_uuid()`
  - `customer_id UUID NOT NULL UNIQUE FK -> user_profiles(id)`
  - `seller_id UUID NOT NULL FK -> seller_profiles(id)`
  - `fulfilment_type TEXT NULL CHECK (fulfilment_type IS NULL OR fulfilment_type IN ('DELIVERY', 'PICKUP'))`
  - `created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`
  - `updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`
- **Key Constraint:** `UNIQUE (id, seller_id)` *(paired with `cart_items` composite FK)*.

#### 21. `cart_items`
Line items inside an authenticated customer's active cart.
- **Privilege Tier:** Standard RW (`SELECT, INSERT, UPDATE, DELETE`).
- **Columns:**
  - `id UUID PK DEFAULT gen_random_uuid()`
  - `cart_id UUID NOT NULL`
  - `seller_id UUID NOT NULL`
  - `listing_id UUID NOT NULL`
  - `quantity NUMERIC(10,3) NOT NULL CHECK (quantity > 0)`
  - `created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`
  - `updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`
- **Composite Constraints:**
  - `FOREIGN KEY (cart_id, seller_id) REFERENCES carts(id, seller_id) ON DELETE CASCADE`
  - `FOREIGN KEY (listing_id, seller_id) REFERENCES seller_listings(id, seller_id)`
  - `UNIQUE (cart_id, listing_id)`

#### 22. `orders`
Central transactional aggregate holding separate Order/Payment/Delivery dimensions, idempotency guard, schedules, COD accounting, stock reservation timestamps, privacy-gated contact fields, and failed-handover tracking.
- **Privilege Tier:** Standard RW (`SELECT, INSERT, UPDATE` — **no `DELETE`**).
- **Columns:**
  - `id UUID PK DEFAULT gen_random_uuid()`
  - `order_number TEXT NOT NULL UNIQUE` *(human-readable receipt code)*
  - `customer_id UUID NOT NULL FK -> user_profiles(id)`
  - `seller_id UUID NOT NULL FK -> seller_profiles(id)`
  - `city_id UUID NOT NULL FK -> cities(id)`
  - `idempotency_key TEXT NOT NULL`
  - **Independent State Dimensions (`OP-08`):**
    - `order_status TEXT NOT NULL DEFAULT 'PLACED' CHECK (...)` *(all 16 states)*
    - `payment_status TEXT NOT NULL DEFAULT 'COD_PENDING' CHECK (...)` *(all 7 states)*
    - `delivery_status TEXT NOT NULL DEFAULT 'NOT_STARTED' CHECK (...)` *(all 7 states)*
  - **Fulfilment & Scheduling (`D-03`, `D-19`, `PBD-15`):**
    - `fulfilment_type TEXT NOT NULL CHECK (fulfilment_type IN ('DELIVERY', 'PICKUP'))`
    - `schedule_type TEXT NOT NULL CHECK (schedule_type IN ('IMMEDIATE', 'SCHEDULED'))`
    - `scheduled_slot_start TIMESTAMPTZ NULL`
    - `scheduled_slot_end TIMESTAMPTZ NULL`
    - `promised_eta_at TIMESTAMPTZ NULL`
    - `revised_eta_at TIMESTAMPTZ NULL`
    - `missed_slot_flag_count SMALLINT NOT NULL DEFAULT 0 CHECK (missed_slot_flag_count BETWEEN 0 AND 2)`
  - **Exception Origin & Cancel Guards:**
    - `unavailable_pref TEXT NOT NULL DEFAULT 'ASK_ME_FIRST' CHECK (unavailable_pref IN ('ASK_ME_FIRST', 'REMOVE_AND_DELIVER_REST', 'CANCEL_ENTIRE_ORDER'))`
    - `unavailable_origin_state TEXT NULL CHECK (unavailable_origin_state IS NULL OR unavailable_origin_state IN ('PLACED', 'ACCEPTED', 'PREPARING'))`
    - `prep_cancel_origin_state TEXT NULL CHECK (prep_cancel_origin_state IS NULL OR prep_cancel_origin_state IN ('PREPARING', 'READY_FOR_PICKUP'))`
    - `prep_cancel_used BOOLEAN NOT NULL DEFAULT FALSE`
    - `cancellation_actor TEXT NULL CHECK (cancellation_actor IS NULL OR cancellation_actor IN ('CUSTOMER', 'SELLER', 'ADMIN', 'SYSTEM'))`
    - `cancellation_reason_code TEXT NULL CHECK (...)` *(13 reason codes from Sec 3.3)*
    - `cancellation_note TEXT NULL`
  - **Contact & Delivery Snapshot (PII Scrubbable per `PBD-01` & `PTS-05`):**
    - `customer_contact_phone TEXT NULL` *(required at placement; nulled ONLY upon post-closure account deletion anonymization; masked at API level once 2h issue window closes with `complaint_open = FALSE`)*
    - `delivery_area_id UUID NULL FK -> faisalabad_areas(id)`
    - `delivery_address_snapshot JSONB NULL` *(frozen `{address_id, area_id, label, street_address, landmark, lat, lng}`; `street_address`/`landmark`/`lat`/`lng` nulled on account anonymization while `delivery_area_id` stays intact)*
    - `pickup_code TEXT NULL` *(nullable placeholder reserved for Phase 2 Pickup PIN `PBD-14`)*
  - **COD Financials (`D-14`, `D-15`, `D-16`):**
    - `items_subtotal_pkr NUMERIC(10,2) NOT NULL CHECK (items_subtotal_pkr >= 0)`
    - `delivery_fee_pkr NUMERIC(10,2) NOT NULL CHECK (delivery_fee_pkr >= 0)`
    - `platform_fee_pkr NUMERIC(10,2) NOT NULL DEFAULT 0.00 CHECK (platform_fee_pkr >= 0)`
    - `commission_rate_bps INT NOT NULL DEFAULT 0 CHECK (commission_rate_bps BETWEEN 0 AND 10000)`
    - `commission_amount_pkr NUMERIC(10,2) NOT NULL DEFAULT 0.00 CHECK (commission_amount_pkr >= 0)`
    - `total_cod_due_pkr NUMERIC(10,2) NOT NULL CHECK (total_cod_due_pkr = items_subtotal_pkr + delivery_fee_pkr + platform_fee_pkr)`
    - `collected_cash_pkr NUMERIC(10,2) NULL CHECK (collected_cash_pkr IS NULL OR collected_cash_pkr >= 0)`
  - **Stock & Lifecycle Timestamps:**
    - `stock_reserved_at TIMESTAMPTZ NULL`
    - `stock_restored_at TIMESTAMPTZ NULL`
    - `accepted_at TIMESTAMPTZ NULL`
    - `preparing_started_at TIMESTAMPTZ NULL`
    - `prep_cancel_requested_at TIMESTAMPTZ NULL` *(set when entering `PREP_CANCEL_REQUESTED`; anchors the 20-minute cap)*
    - `ready_for_pickup_at TIMESTAMPTZ NULL`
    - `dispatched_at TIMESTAMPTZ NULL`
    - `handed_over_at TIMESTAMPTZ NULL`
    - `issue_window_ends_at TIMESTAMPTZ NULL`
    - `completed_at TIMESTAMPTZ NULL`
    - `cancelled_at TIMESTAMPTZ NULL`
    - `failed_handover_at TIMESTAMPTZ NULL`
    - `failed_handover_reason TEXT NULL CHECK (failed_handover_reason IS NULL OR failed_handover_reason IN ('CUS_UNREACHABLE', 'CUS_REFUSED_COD', 'CUS_PICKUP_NO_SHOW', 'SEL_FAILED'))`
    - `failed_handover_evidence_note TEXT NULL`
    - `failed_handover_image_path TEXT NULL`
    - `failed_handover_admin_status TEXT NULL CHECK (failed_handover_admin_status IS NULL OR failed_handover_admin_status IN ('PENDING_REVIEW', 'VERIFIED_CUSTOMER_CAUSED', 'DISMISSED'))`
    - `failed_handover_verified_by UUID NULL FK -> user_profiles(id)`
    - `failed_handover_verified_at TIMESTAMPTZ NULL`
    - `complaint_open BOOLEAN NOT NULL DEFAULT FALSE`
    - `created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`
    - `updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`
- **Critical Constraints & Indexes:**
  - `UNIQUE (id, seller_id)` *(referenced by `order_item_snapshots`, `stock_movements`, and `order_change_proposals`)*
  - `UNIQUE (id, customer_id, seller_id)` *(referenced by `order_complaints` and `reviews` to guarantee matching parties)*
  - `UNIQUE (customer_id, idempotency_key)` *(final schema invariant under `READ COMMITTED` lock-first placement `04` Sec 4.4)*
  - `FOREIGN KEY (delivery_area_id, city_id) REFERENCES faisalabad_areas(id, city_id)` *(PostgreSQL `MATCH SIMPLE`: whenever `delivery_area_id IS NOT NULL`, it must belong to `city_id`)*
  - `CONSTRAINT chk_orders_state_matrix` *(Section 3.2)*
  - `CHECK (stock_restored_at IS NULL OR stock_reserved_at IS NOT NULL)`
  - `CHECK ((schedule_type = 'IMMEDIATE' AND scheduled_slot_start IS NULL AND scheduled_slot_end IS NULL) OR (schedule_type = 'SCHEDULED' AND scheduled_slot_start IS NOT NULL AND scheduled_slot_end > scheduled_slot_start))`
  - `INDEX ix_orders_customer_status ON orders (customer_id, order_status, created_at DESC);` *(supports fast max-3 `PLACED` cap count & history)*
  - `INDEX ix_orders_seller_queue ON orders (seller_id, order_status, created_at DESC);`
  - `INDEX ix_orders_reliability_30d ON orders (seller_id, accepted_at, created_at) WHERE order_status <> 'PLACED';`
  - `INDEX ix_orders_op09_30d ON orders (customer_id, failed_handover_at) WHERE order_status = 'FAILED_HANDOVER' AND failed_handover_admin_status = 'VERIFIED_CUSTOMER_CAUSED';`

#### 23. `order_item_snapshots`
Single aggregated line per `(order_id, listing_id)` freezing original ordered name/unit/price (`D-05`, `04` Sec 4.3), with composite ownership FKs guaranteeing `listing_id` belongs to the exact same `seller_id` as `order_id`.
- **Privilege Tier:** Snapshot Column-Restricted (`SELECT, INSERT` + **`UPDATE (active_quantity, active_line_total_pkr, line_status, updated_at)` ONLY**; zero `DELETE` grant, zero `UPDATE` on `snapshot_*`/`original_*` columns).
- **Columns:**
  - `id UUID PK DEFAULT gen_random_uuid()`
  - `order_id UUID NOT NULL`
  - `seller_id UUID NOT NULL` *(denormalized solely to enforce composite seller ownership across `orders`, `seller_listings`, and `stock_movements`)*
  - `listing_id UUID NOT NULL`
  - `global_product_id UUID NULL FK -> global_products(id) ON DELETE SET NULL`
  - `snapshot_name_en TEXT NOT NULL`
  - `snapshot_name_ur TEXT NOT NULL`
  - `snapshot_unit_type TEXT NOT NULL`
  - `snapshot_custom_unit TEXT NULL`
  - `snapshot_unit_price_pkr NUMERIC(10,2) NOT NULL CHECK (snapshot_unit_price_pkr > 0)`
  - `original_quantity NUMERIC(10,3) NOT NULL CHECK (original_quantity >= 0)`
  - `original_line_total_pkr NUMERIC(10,2) NOT NULL CHECK (original_line_total_pkr = ROUND(snapshot_unit_price_pkr * original_quantity, 2))`
  - `added_via_proposal_id UUID NULL` *(`NULL` for items present at order placement)*
  - `active_quantity NUMERIC(10,3) NOT NULL CHECK (active_quantity >= 0)`
  - `active_line_total_pkr NUMERIC(10,2) NOT NULL CHECK (active_line_total_pkr = ROUND(snapshot_unit_price_pkr * active_quantity, 2))`
  - `line_status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK (line_status IN ('ACTIVE', 'REMOVED_UNAVAILABLE', 'REMOVED_BY_MODIFICATION'))`
  - `created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`
  - `updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`
- **Composite Constraints & Indexes:**
  - `UNIQUE (order_id, listing_id)`
  - `UNIQUE (id, order_id, listing_id, seller_id)` *(referenced by `stock_movements` composite FK)*
  - `FOREIGN KEY (order_id, seller_id) REFERENCES orders(id, seller_id)` *(guarantees `seller_id` matches the order)*
  - `FOREIGN KEY (listing_id, seller_id) REFERENCES seller_listings(id, seller_id) ON DELETE RESTRICT` *(guarantees the snapshot's listing belongs to the order's seller)*
  - `FOREIGN KEY (added_via_proposal_id, order_id) REFERENCES order_change_proposals(id, order_id)` *(PostgreSQL `MATCH SIMPLE`: when `added_via_proposal_id IS NOT NULL`, it must belong to this same order)*
  - `CHECK (original_quantity > 0 OR added_via_proposal_id IS NOT NULL)`

#### 24. `stock_movements` *(Append-Only Inventory Ledger)*
Immutable signed inventory deltas backing atomic `NUMERICAL` reservations, post-reservation modifications, `stock_mode` lock checks, and exact 1-to-1 idempotent restorations (`04` Sec 4.3 v2.8).
- **Privilege Tier:** Append-Only (`SELECT, INSERT` only — **no `UPDATE`/`DELETE`**).
- **Columns:**
  - `id UUID PK DEFAULT gen_random_uuid()`
  - `order_id UUID NOT NULL`
  - `seller_id UUID NOT NULL` *(enforces seller identity across order, listing, snapshot, and reversal row)*
  - `listing_id UUID NOT NULL`
  - `order_item_snapshot_id UUID NOT NULL`
  - `movement_type TEXT NOT NULL CHECK (movement_type IN ('RESERVE', 'RESTORE', 'RESERVE_ADJUST', 'RESTORE_ADJUST'))`
  - `operation_id UUID NULL` *(identifies the adjustment `order_change_proposals.id` operation; for `RESTORE_ADJUST`, must match the target `RESERVE_ADJUST.operation_id`)*
  - `quantity_delta NUMERIC(10,3) NOT NULL CHECK (quantity_delta <> 0)`
  - `reversed_movement_id UUID NULL`
  - `created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`
- **Cross-Reference Composite FKs, Constraints & Partial Unique Indexes:**
  - `UNIQUE (id, order_id, listing_id, seller_id)` *(target for same-order/same-listing/same-seller reversal FK)*
  - `FOREIGN KEY (order_id, seller_id) REFERENCES orders(id, seller_id)`
  - `FOREIGN KEY (listing_id, seller_id) REFERENCES seller_listings(id, seller_id)`
  - `FOREIGN KEY (order_item_snapshot_id, order_id, listing_id, seller_id) REFERENCES order_item_snapshots(id, order_id, listing_id, seller_id)` *(guarantees snapshot, order, listing, and seller all belong together)*
  - `FOREIGN KEY (reversed_movement_id, order_id, listing_id, seller_id) REFERENCES stock_movements(id, order_id, listing_id, seller_id)` *(PostgreSQL `MATCH SIMPLE`: a reversal can only reference a movement for the exact same order, listing, and seller)*
  - `CHECK (reversed_movement_id IS NULL OR reversed_movement_id <> id)`
  - `CHECK ((movement_type IN ('RESERVE', 'RESERVE_ADJUST') AND quantity_delta < 0 AND reversed_movement_id IS NULL) OR (movement_type IN ('RESTORE', 'RESTORE_ADJUST') AND quantity_delta > 0 AND reversed_movement_id IS NOT NULL))`
  - `CHECK ((movement_type IN ('RESERVE', 'RESTORE') AND operation_id IS NULL) OR (movement_type IN ('RESERVE_ADJUST', 'RESTORE_ADJUST') AND operation_id IS NOT NULL))`
  - `CREATE UNIQUE INDEX uq_stock_movements_initial ON stock_movements (order_id, listing_id, movement_type) WHERE movement_type IN ('RESERVE', 'RESTORE');`
  - `CREATE UNIQUE INDEX uq_stock_movements_adjust_reserve_op ON stock_movements (order_id, listing_id, operation_id) WHERE movement_type = 'RESERVE_ADJUST';`
  - `CREATE UNIQUE INDEX uq_stock_movements_adjust_restore_op ON stock_movements (order_id, listing_id, operation_id, reversed_movement_id) WHERE movement_type = 'RESTORE_ADJUST';`
  - `CREATE UNIQUE INDEX uq_stock_movements_reversed_id ON stock_movements (reversed_movement_id) WHERE reversed_movement_id IS NOT NULL;`
  - `INDEX ix_stock_movements_listing_unresolved ON stock_movements (listing_id, movement_type) WHERE movement_type IN ('RESERVE', 'RESERVE_ADJUST');` *(accelerates `PATCH /listings/{id}` `stock_mode` lock check)*
- **Database Trigger Enforcement for Exact 1-to-1 Reversals (`BEFORE INSERT` with `FOR UPDATE` Lock via Scoped `SECURITY DEFINER`):**
  - *Why `SECURITY DEFINER` Owned by `sabziwala_stock_lock_owner`:* PostgreSQL requires `UPDATE` privilege (and `FOR UPDATE` RLS pass) on `public.stock_movements` to execute `SELECT ... FOR UPDATE`. Keeping `sabziwala_api_role` strictly append-only (`SELECT, INSERT` only) while running the trigger as `SECURITY INVOKER` would fail at runtime with `permission denied for table stock_movements`. Moving **only** this validation trigger to a dedicated `NOLOGIN NOINHERIT NOBYPASSRLS` owner role (`sabziwala_stock_lock_owner`) preserves `sabziwala_api_role`'s strict `SELECT, INSERT` boundary while enabling `FOR UPDATE` row serialization.
  - *Invariant:* Both cancellation and post-reservation modifications (`MODIFICATION_REQUESTED`) reverse an unreversed `RESERVE` strictly via `RESTORE` (`operation_id = NULL`) and any unreversed `RESERVE_ADJUST` strictly via `RESTORE_ADJUST` (`operation_id = target.operation_id`, tracing both reservation and restoration to the exact same adjustment operation); if a reduced positive quantity remains in a modification, a fresh `RESERVE_ADJUST` (`operation_id = mod_id`) is inserted for that remaining quantity.
  - *Locking Trigger (`trg_stock_movements_validate_reversal`):* Static PL/pgSQL (zero dynamic SQL), minimal trusted `search_path = pg_catalog` (excluding `public` completely since every object reference is explicitly schema-qualified: `public.stock_movements`, `pg_catalog.abs`), preserving the same-order/listing/seller composite FK and `uq_stock_movements_reversed_id` while serializing concurrent reversals under `READ COMMITTED`:
    ```sql
    CREATE OR REPLACE FUNCTION public.fn_validate_stock_movement_reversal()
    RETURNS TRIGGER
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog
    AS $$
    DECLARE
        v_target RECORD;
    BEGIN
        IF NEW.movement_type NOT IN ('RESTORE', 'RESTORE_ADJUST') THEN
            RETURN NEW;
        END IF;

        IF NEW.reversed_movement_id IS NULL THEN
            RAISE EXCEPTION 'Reversal movement % requires reversed_movement_id', NEW.movement_type
                USING ERRCODE = 'check_violation';
        END IF;

        -- Lock the referenced reservation row as sabziwala_stock_lock_owner so concurrent reversals serialize
        SELECT id, order_id, listing_id, seller_id,
               movement_type, operation_id, quantity_delta
        INTO v_target
        FROM public.stock_movements
        WHERE id = NEW.reversed_movement_id
        FOR UPDATE;

        IF NOT FOUND THEN
            RAISE EXCEPTION 'Referenced stock_movement % does not exist', NEW.reversed_movement_id
                USING ERRCODE = 'foreign_key_violation';
        END IF;

        -- Defensive party match alongside composite FK
        IF v_target.order_id <> NEW.order_id
           OR v_target.listing_id <> NEW.listing_id
           OR v_target.seller_id <> NEW.seller_id THEN
            RAISE EXCEPTION 'Reversal order/listing/seller mismatch for target %', v_target.id
                USING ERRCODE = 'foreign_key_violation';
        END IF;

        -- Rule 1 & Rule 2: Strict 1-to-1 movement_type pairing
        IF NEW.movement_type = 'RESTORE' AND v_target.movement_type <> 'RESERVE' THEN
            RAISE EXCEPTION 'RESTORE may reverse only RESERVE (target % has type %)',
                v_target.id, v_target.movement_type
                USING ERRCODE = 'check_violation';
        END IF;

        IF NEW.movement_type = 'RESTORE_ADJUST' AND v_target.movement_type <> 'RESERVE_ADJUST' THEN
            RAISE EXCEPTION 'RESTORE_ADJUST may reverse only RESERVE_ADJUST (target % has type %)',
                v_target.id, v_target.movement_type
                USING ERRCODE = 'check_violation';
        END IF;

        -- Rule 3: Exact adjustment operation_id matching
        IF NEW.movement_type = 'RESTORE_ADJUST'
           AND NEW.operation_id IS DISTINCT FROM v_target.operation_id THEN
            RAISE EXCEPTION 'RESTORE_ADJUST operation_id (%) must match target RESERVE_ADJUST operation_id (%)',
                NEW.operation_id, v_target.operation_id
                USING ERRCODE = 'check_violation';
        END IF;

        -- Rule 4: Exact quantity match
        IF NEW.quantity_delta <> pg_catalog.abs(v_target.quantity_delta) THEN
            RAISE EXCEPTION 'Reversal quantity % does not match ABS(%) for target %',
                NEW.quantity_delta, v_target.quantity_delta, v_target.id
                USING ERRCODE = 'check_violation';
        END IF;

        -- Rule 5: Validate target has not already been reversed under the FOR UPDATE lock
        IF EXISTS (
            SELECT 1
            FROM public.stock_movements r
            WHERE r.reversed_movement_id = v_target.id
        ) THEN
            RAISE EXCEPTION 'Target reservation movement % has already been reversed', v_target.id
                USING ERRCODE = 'unique_violation';
        END IF;

        RETURN NEW;
    END;
    $$;

    -- Ownership transfer runs via Section 5 Item 3 (grants temporary CREATE on schema public + non-inheriting/transient membership)
    -- ALTER FUNCTION public.fn_validate_stock_movement_reversal() OWNER TO sabziwala_stock_lock_owner;

    CREATE TRIGGER trg_stock_movements_validate_reversal
    BEFORE INSERT ON public.stock_movements
    FOR EACH ROW
    WHEN (NEW.movement_type IN ('RESTORE', 'RESTORE_ADJUST'))
    EXECUTE FUNCTION public.fn_validate_stock_movement_reversal();
    ```
  - **Mandatory Integration Test Suite (`STATUS: EXECUTION PENDING` — Must Run Against Live PostgreSQL 15/16+ Strictly as `sabziwala_api_role`, Never DB Owner):**
    1. *Append-Only Boundary Check (`42501`):* Verify direct `UPDATE` and `DELETE` on `public.stock_movements` as `sabziwala_api_role` fail with SQLSTATE `42501` (`insufficient_privilege`).
    2. *Valid Reversals Commit Under `sabziwala_api_role`:* Verify `sabziwala_api_role` inserts valid `RESERVE` → `RESTORE` (`operation_id IS NULL`) and `RESERVE_ADJUST` → `RESTORE_ADJUST` (matching `operation_id`, exact `pg_catalog.abs(quantity_delta)`) without permission errors and commits cleanly.
    3. *Negative Invariant Enforcement:* Verify every invalid reversal attempted as `sabziwala_api_role` fails with the expected SQLSTATE/message: `RESTORE` targeting `RESERVE_ADJUST` (`23514` `check_violation`), `RESTORE_ADJUST` targeting `RESERVE` (`23514`), `RESTORE_ADJUST` with mismatched `operation_id` (`23514`), mismatched `quantity_delta` (`23514`), and cross-order/listing/seller `reversed_movement_id` (`23503` `foreign_key_violation`).
    4. *Concurrent `FOR UPDATE` Wait + Serialization Check (`23505`):* Run two concurrent `sabziwala_api_role` `READ COMMITTED` sessions: Tx A inserts a `RESTORE`/`RESTORE_ADJUST` (acquiring the `FOR UPDATE` lock inside `fn_validate_stock_movement_reversal()`) and pauses before `COMMIT`; Tx B executes its competing reversal `INSERT` and is verified via `pg_stat_activity` (`wait_event_type = 'Lock'`, `wait_event = 'transactionid'` / blocked on Tx A) and elapsed wait timing to **genuinely wait on Tx A**; once Tx A commits, Tx B resumes under `READ COMMITTED`, observes the committed reversal row, and fails deterministically with `23505` (`unique_violation`) with zero double-restoration.
    5. *Public Role Exposure Check:* Verify `anon` and `authenticated` have zero `EXECUTE` privilege on `public.fn_validate_stock_movement_reversal()` (`42501`) and zero `SELECT`/`INSERT`/`UPDATE`/`DELETE` privilege on `public.stock_movements` (`42501`).
    6. *Trigger-Owner, Schema & Membership Hardening Check:* Verify via `pg_roles` that `sabziwala_stock_lock_owner` has `rolcanlogin = false`, `rolinherit = false`, and `rolbypassrls = false`, holds `USAGE` (`true`) but **not** `CREATE` (`false`) on `public` (`pg_catalog.has_schema_privilege`), and that the migration role does not inherit `sabziwala_stock_lock_owner` table privileges (`pg_auth_members.inherit_option = false` / `pg_has_role(..., 'USAGE') = false` on PG 16+, or `pg_has_role(..., 'MEMBER') = false` after transient `REVOKE` on PG 15).

#### 25. `order_change_proposals`
Records `OP-05` (*Ask me first* unavailable-item proposals) and `D-20` (pre-prep customer modification requests) cleanly with `origin_state` and atomic `operation_id` support.
- **Privilege Tier:** Standard RW (`SELECT, INSERT, UPDATE`).
- **Columns:**
  - `id UUID PK DEFAULT gen_random_uuid()` *(serves as `operation_id` in `stock_movements` when approved post-reserve!)*
  - `order_id UUID NOT NULL`
  - `seller_id UUID NOT NULL`
  - `proposal_type TEXT NOT NULL CHECK (proposal_type IN ('UNAVAILABLE_ASK_FIRST', 'CUSTOMER_MODIFICATION'))`
  - `origin_state TEXT NOT NULL CHECK (origin_state IN ('PLACED', 'ACCEPTED', 'PREPARING'))`
  - `initiated_by UUID NOT NULL FK -> user_profiles(id)`
  - `status TEXT NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING', 'APPROVED', 'REJECTED', 'EXPIRED', 'CANCELLED'))`
  - `proposed_subtotal_pkr NUMERIC(10,2) NOT NULL CHECK (proposed_subtotal_pkr >= 0)`
  - `promised_eta_at TIMESTAMPTZ NULL`
  - `reason_note TEXT NULL`
  - `expires_at TIMESTAMPTZ NOT NULL`
  - `responded_at TIMESTAMPTZ NULL`
  - `created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`
- **Key Constraints & Indexes:**
  - `UNIQUE (id, order_id)` *(referenced by `order_item_snapshots.added_via_proposal_id`)*
  - `UNIQUE (id, seller_id)` *(referenced by `order_change_proposal_items`)*
  - `FOREIGN KEY (order_id, seller_id) REFERENCES orders(id, seller_id)`
  - `CREATE UNIQUE INDEX uq_order_change_proposals_active ON order_change_proposals (order_id) WHERE status = 'PENDING';`

#### 26. `order_change_proposal_items`
Structured item-level diffs belonging to an `order_change_proposals` record, with composite FKs ensuring proposed substitutions/additions only target the same seller's listings.
- **Privilege Tier:** Standard RW (`SELECT, INSERT, UPDATE`).
- **Columns:**
  - `id UUID PK DEFAULT gen_random_uuid()`
  - `proposal_id UUID NOT NULL`
  - `seller_id UUID NOT NULL`
  - `action TEXT NOT NULL CHECK (action IN ('REMOVE', 'SUBSTITUTE', 'SET_QTY', 'ADD'))`
  - `source_listing_id UUID NULL` *(`NULL` only on `ADD`)*
  - `target_listing_id UUID NULL` *(`NULL` only on `REMOVE`)*
  - `old_quantity NUMERIC(10,3) NOT NULL DEFAULT 0 CHECK (old_quantity >= 0)`
  - `new_quantity NUMERIC(10,3) NOT NULL DEFAULT 0 CHECK (new_quantity >= 0)`
  - `target_unit_price_pkr NUMERIC(10,2) NULL` *(frozen price if `ADD` or `SUBSTITUTE`)*
- **Composite Constraints:**
  - `FOREIGN KEY (proposal_id, seller_id) REFERENCES order_change_proposals(id, seller_id) ON DELETE CASCADE`
  - `FOREIGN KEY (source_listing_id, seller_id) REFERENCES seller_listings(id, seller_id)` *(PostgreSQL `MATCH SIMPLE`)*
  - `FOREIGN KEY (target_listing_id, seller_id) REFERENCES seller_listings(id, seller_id)` *(PostgreSQL `MATCH SIMPLE`)*

#### 27. `order_status_history` *(Append-Only Audit Trail)*
Every transition across Order, Payment, or Delivery status writes 1 immutable row (`02` Sec 7 #5).
- **Privilege Tier:** Append-Only (`SELECT, INSERT` only — **no `UPDATE`/`DELETE`**).
- **Columns:**
  - `id UUID PK DEFAULT gen_random_uuid()`
  - `order_id UUID NOT NULL FK -> orders(id)`
  - `from_order_status TEXT NULL`
  - `to_order_status TEXT NOT NULL`
  - `from_payment_status TEXT NULL`
  - `to_payment_status TEXT NOT NULL`
  - `from_delivery_status TEXT NULL`
  - `to_delivery_status TEXT NOT NULL`
  - `actor_user_id UUID NULL FK -> user_profiles(id)` *(`NULL` when executed by system timer)*
  - `actor_role TEXT NOT NULL CHECK (actor_role IN ('customer', 'seller', 'operational_admin', 'super_admin', 'system'))`
  - `reason_code TEXT NULL`
  - `note TEXT NULL`
  - `created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`
- **Key Index:** `INDEX ix_order_status_history_order_created ON order_status_history (order_id, created_at ASC);`

---

### Cluster D: Complaints, COD Discrepancies, Reviews, Moderation, Monitors, Jobs & Notifications (`10 Tables`)

#### 28. `order_complaints`
Order quality/fulfilment disputes filed within the 2-hour issue window (`D-18`, `D-26`, `PBD-17`). Opening a complaint sets `orders.complaint_open = TRUE`, locking reviews and keeping `customer_contact_phone`/seller call access open until resolved.
- **Privilege Tier:** Standard RW (`SELECT, INSERT, UPDATE`).
- **Columns:**
  - `id UUID PK DEFAULT gen_random_uuid()`
  - `order_id UUID NOT NULL`
  - `customer_id UUID NOT NULL`
  - `seller_id UUID NOT NULL`
  - `complaint_type TEXT NOT NULL CHECK (complaint_type IN ('SPOILED_ITEM', 'WRONG_WEIGHT', 'MISSING_ITEM', 'LATE_HANDOVER', 'BEHAVIOR', 'OTHER'))`
  - `description TEXT NOT NULL`
  - `seller_response TEXT NULL`
  - `status TEXT NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN', 'UNDER_ADMIN_REVIEW', 'RESOLVED_DISMISSED', 'RESOLVED_SELLER_REMEDY', 'RESOLVED_SELLER_HOLD'))`
  - `admin_verdict_notes TEXT NULL`
  - `resolved_by UUID NULL FK -> user_profiles(id)`
  - `resolved_at TIMESTAMPTZ NULL`
  - `created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`
  - `updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`
- **Composite Constraints & Indexes:**
  - `FOREIGN KEY (order_id, customer_id, seller_id) REFERENCES orders(id, customer_id, seller_id)` *(guarantees complaint `customer_id` and `seller_id` match the order)*
  - `INDEX ix_order_complaints_open ON order_complaints (status, created_at ASC) WHERE status IN ('OPEN', 'UNDER_ADMIN_REVIEW');`

#### 29. `cod_discrepancies`
Tracks COD cash reconciliation disputes separate from product quality complaints (`D-14`, `OP-08`, Monitor 5/5 `> 24h`).
- **Privilege Tier:** Standard RW (`SELECT, INSERT, UPDATE`).
- **Columns:**
  - `id UUID PK DEFAULT gen_random_uuid()`
  - `order_id UUID NOT NULL UNIQUE FK -> orders(id)`
  - `reported_by UUID NOT NULL FK -> user_profiles(id)`
  - `reported_by_role TEXT NOT NULL CHECK (reported_by_role IN ('customer', 'seller'))`
  - `expected_cash_pkr NUMERIC(10,2) NOT NULL CHECK (expected_cash_pkr >= 0)`
  - `claimed_cash_pkr NUMERIC(10,2) NOT NULL CHECK (claimed_cash_pkr >= 0)`
  - `description TEXT NOT NULL`
  - `status TEXT NOT NULL DEFAULT 'DISCREPANCY_REPORTED' CHECK (status IN ('DISCREPANCY_REPORTED', 'UNDER_ADMIN_INVESTIGATION', 'RESOLVED_ADJUSTED', 'RESOLVED_CONFIRMED'))`
  - `admin_adjusted_cash_pkr NUMERIC(10,2) NULL CHECK (admin_adjusted_cash_pkr IS NULL OR admin_adjusted_cash_pkr >= 0)`
  - `admin_verdict_notes TEXT NULL`
  - `resolved_by UUID NULL FK -> user_profiles(id)`
  - `resolved_at TIMESTAMPTZ NULL`
  - `created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`
  - `updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`
- **Key Index:** `INDEX ix_cod_discrepancies_overdue ON cod_discrepancies (created_at ASC) WHERE status = 'DISCREPANCY_REPORTED';`

#### 30. `dispute_evidence_files`
Private `dispute-evidence` bucket attachments belonging strictly to either an `order_complaints` row OR a `cod_discrepancies` row (`PTS-06`).
- **Privilege Tier:** Evidence Append/Remove (`SELECT, INSERT, DELETE` — **no `UPDATE`** so uploaded evidence metadata/paths cannot be silently swapped).
- **Columns:**
  - `id UUID PK DEFAULT gen_random_uuid()`
  - `complaint_id UUID NULL FK -> order_complaints(id) ON DELETE CASCADE`
  - `cod_discrepancy_id UUID NULL FK -> cod_discrepancies(id) ON DELETE CASCADE`
  - `uploaded_by UUID NOT NULL FK -> user_profiles(id)`
  - `storage_path TEXT NOT NULL`
  - `mime_type TEXT NOT NULL`
  - `file_size_bytes INT NOT NULL CHECK (file_size_bytes > 0)`
  - `created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`
- **Constraint:** `CHECK (num_nonnulls(complaint_id, cod_discrepancy_id) = 1)` *(real FKs without untyped polymorphism)*.

#### 31. `reviews`
Verified-order customer reviews (`D-18`, `02` Sec 2 #6: unlocked only when `order_status = 'COMPLETED'` AND `complaint_open = FALSE`).
- **Privilege Tier:** Standard RW (`SELECT, INSERT, UPDATE`).
- **Columns:**
  - `id UUID PK DEFAULT gen_random_uuid()`
  - `order_id UUID NOT NULL UNIQUE`
  - `customer_id UUID NOT NULL`
  - `seller_id UUID NOT NULL`
  - `rating SMALLINT NOT NULL CHECK (rating BETWEEN 1 AND 5)`
  - `comment_text TEXT NULL`
  - `image_paths JSONB NOT NULL DEFAULT '[]'::jsonb`
  - `moderation_status TEXT NOT NULL DEFAULT 'PUBLISHED' CHECK (moderation_status IN ('PUBLISHED', 'HIDDEN_BY_ADMIN'))`
  - `moderated_by UUID NULL FK -> user_profiles(id)`
  - `moderation_reason TEXT NULL`
  - `moderated_at TIMESTAMPTZ NULL`
  - `created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`
- **Composite Constraints & Indexes:**
  - `FOREIGN KEY (order_id, customer_id, seller_id) REFERENCES orders(id, customer_id, seller_id)` *(guarantees a review can never credit the wrong seller or customer)*
  - `INDEX ix_reviews_seller_published ON reviews (seller_id, created_at DESC) WHERE moderation_status = 'PUBLISHED';`

#### 32. `moderation_actions`
Audited manual enforcement actions for both Customers (`OP-09` 3-failed-handover reviews, `<= 14d` Operational Admin restriction vs Super-Admin permanent ban) and Sellers (`ON_HOLD`, `SUSPENDED`, `PERMANENT_BAN`) (`PBD-13`, `PBD-18`).
- **Privilege Tier:** Append-Only + Expiry Update (`SELECT, INSERT, UPDATE(is_active, lifted_by, lifted_at)`).
- **Columns:**
  - `id UUID PK DEFAULT gen_random_uuid()`
  - `target_user_id UUID NOT NULL FK -> user_profiles(id)`
  - `target_seller_id UUID NULL`
  - `trigger_source TEXT NOT NULL CHECK (trigger_source IN ('OP09_3_FAILED_HANDOVERS', 'COMPLAINT_VERDICT', 'COD_DISCREPANCY', 'SELLER_VERIFICATION', 'LISTING_MODERATION', 'MANUAL'))`
  - `action_type TEXT NOT NULL CHECK (action_type IN ('DISMISSED_NO_ACTION', 'FORMAL_WARNING', 'TEMP_CUSTOMER_RESTRICTION', 'TEMP_SELLER_HOLD', 'INDEFINITE_SUSPENSION', 'PERMANENT_BAN', 'REINSTATED'))`
  - `duration_days INT NULL`
  - `expires_at TIMESTAMPTZ NULL`
  - `is_active BOOLEAN NOT NULL DEFAULT TRUE`
  - `reason TEXT NOT NULL`
  - `acted_by UUID NOT NULL FK -> user_profiles(id)`
  - `acted_by_role TEXT NOT NULL CHECK (acted_by_role IN ('operational_admin', 'super_admin'))`
  - `lifted_by UUID NULL FK -> user_profiles(id)`
  - `lifted_at TIMESTAMPTZ NULL`
  - `created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`
- **Ownership, Role-Boundary & Limit Checks (`PBD-18`):**
  - `FOREIGN KEY (target_seller_id, target_user_id) REFERENCES seller_profiles(id, user_id)` *(PostgreSQL `MATCH SIMPLE`: when `target_seller_id IS NOT NULL`, `target_user_id` must own that shop)*
  - `CHECK (action_type <> 'TEMP_CUSTOMER_RESTRICTION' OR (duration_days BETWEEN 1 AND 14 AND expires_at IS NOT NULL))`
  - `CHECK (action_type NOT IN ('INDEFINITE_SUSPENSION', 'PERMANENT_BAN') OR acted_by_role = 'super_admin')`

#### 33. `order_monitor_states`
Stores idempotent alert timestamps and escalation pause accumulators for the **5 Periodic 60s Sweep Monitors** (`02` Sec 8, `04` Sec 4.6).
- **Privilege Tier:** Standard RW (`SELECT, INSERT, UPDATE, DELETE`).
- **Columns:**
  - `order_id UUID PK FK -> orders(id)`
  - `escalation_paused_at TIMESTAMPTZ NULL` *(non-null while `PREP_CANCEL_REQUESTED` or `ADMIN_ESCALATED` pauses Preparing/Pickup monitors)*
  - `preparing_paused_seconds INT NOT NULL DEFAULT 0 CHECK (preparing_paused_seconds >= 0)`
  - `pickup_paused_seconds INT NOT NULL DEFAULT 0 CHECK (pickup_paused_seconds >= 0)`
  - `accepted_warned_at TIMESTAMPTZ NULL` *(Monitor 1/5: Accepted > 30m)*
  - `preparing_warned_at TIMESTAMPTZ NULL` *(Monitor 2/5: Preparing > 60m)*
  - `dispatched_warned_at TIMESTAMPTZ NULL` *(Monitor 3/5: Out for Delivery > 3h)*
  - `pickup_noshow_prompted_at TIMESTAMPTZ NULL` *(Monitor 4/5: Pickup Ready 2h or Shop Close)*
  - `pickup_admin_flagged_at TIMESTAMPTZ NULL` *(Monitor 4/5: +60m Admin escalation flag)*
  - `discrepancy_overdue_flagged_at TIMESTAMPTZ NULL` *(Monitor 5/5: Open Discrepancy > 24h)*
  - `updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`

#### 34. `scheduled_jobs`
Durable PostgreSQL timer queue executing all **8 state-changing timers** (`04` Sec 4.6).
- **Privilege Tier:** Standard RW (`SELECT, INSERT, UPDATE`).
- **Columns:**
  - `id UUID PK DEFAULT gen_random_uuid()`
  - `order_id UUID NOT NULL FK -> orders(id)`
  - `job_type TEXT NOT NULL CHECK (job_type IN ('OP01_SELLER_RESPONSE', 'D20_MODIFICATION_TIMEOUT', 'OP05_UNAVAILABLE_TIMEOUT', 'OP03_PREP_CANCEL_SELLER', 'OP03_PREP_CANCEL_ADMIN', 'OP04_DISPATCH_INTERCEPT', 'OP07_MISSED_SLOT_CHECK', 'OP06_HANDOVER_AUTOCOMPLETE'))`
  - `status TEXT NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING', 'EXECUTED', 'CANCELLED', 'FAILED'))`
  - `run_at TIMESTAMPTZ NOT NULL` *(immutable original SLA target)*
  - `next_retry_at TIMESTAMPTZ NOT NULL` *(polled due time; initialized equal to `run_at`)*
  - `attempts SMALLINT NOT NULL DEFAULT 0 CHECK (attempts >= 0)`
  - `max_attempts SMALLINT NOT NULL DEFAULT 5 CHECK (max_attempts >= 1)`
  - `last_error TEXT NULL`
  - `payload_json JSONB NOT NULL DEFAULT '{}'::jsonb`
  - `executed_at TIMESTAMPTZ NULL`
  - `cancelled_at TIMESTAMPTZ NULL`
  - `created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`
- **Exact Required Indexes (`04` Sec 4.6):**
  - `CREATE UNIQUE INDEX uq_scheduled_jobs_active_order_type ON scheduled_jobs (order_id, job_type) WHERE status = 'PENDING';`
  - `CREATE INDEX ix_scheduled_jobs_due ON scheduled_jobs (next_retry_at) WHERE status = 'PENDING';`

#### 35. `notifications`
Authoritative bilingual EN/UR in-app notification feed (`04` Sec 4.5).
- **Privilege Tier:** Notification Read-State Only Update (`SELECT, INSERT, UPDATE (is_read, read_at)` — API cannot modify copy, deep-link route, or recipient ownership after insert).
- **Columns:**
  - `id UUID PK DEFAULT gen_random_uuid()`
  - `user_id UUID NOT NULL FK -> user_profiles(id)`
  - `target_role TEXT NOT NULL CHECK (target_role IN ('customer', 'seller', 'operational_admin', 'super_admin'))`
  - `order_id UUID NULL FK -> orders(id)`
  - `idempotency_key TEXT NOT NULL UNIQUE` *(recipient-distinguishing format: `order:{id}:{event}:{seq}:user:{uid}:{role}`)*
  - `title_en TEXT NOT NULL`
  - `title_ur TEXT NOT NULL`
  - `body_en TEXT NOT NULL`
  - `body_ur TEXT NOT NULL`
  - `deep_link_route TEXT NOT NULL`
  - `is_read BOOLEAN NOT NULL DEFAULT FALSE`
  - `read_at TIMESTAMPTZ NULL`
  - `created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`
- **Key Constraints & Indexes:**
  - `UNIQUE (id, user_id, target_role, idempotency_key)` *(referenced by `notification_outbox` so outbox delivery metadata can never drift from its parent notification)*
  - `INDEX ix_notifications_user_feed ON notifications (user_id, target_role, created_at DESC);`

#### 36. `notification_outbox`
Transactional FCM dispatch queue committed in the same transaction as order/dispute transitions (`04` Sec 4.5).
- **Privilege Tier:** Standard RW (`SELECT, INSERT, UPDATE`).
- **Columns:**
  - `id UUID PK DEFAULT gen_random_uuid()`
  - `notification_id UUID NOT NULL UNIQUE`
  - `idempotency_key TEXT NOT NULL UNIQUE`
  - `target_user_id UUID NOT NULL`
  - `target_role TEXT NOT NULL CHECK (target_role IN ('customer', 'seller', 'operational_admin', 'super_admin'))`
  - `payload_json JSONB NOT NULL`
  - `status TEXT NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING', 'SENT', 'FAILED'))`
  - `attempts SMALLINT NOT NULL DEFAULT 0 CHECK (attempts >= 0)`
  - `max_attempts SMALLINT NOT NULL DEFAULT 5 CHECK (max_attempts >= 1)`
  - `next_retry_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`
  - `last_error TEXT NULL`
  - `created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`
  - `sent_at TIMESTAMPTZ NULL`
- **Composite Constraint & Key Index (`04` Sec 4.5):**
  - `FOREIGN KEY (notification_id, target_user_id, target_role, idempotency_key) REFERENCES notifications(id, user_id, target_role, idempotency_key)`
  - `CREATE INDEX ix_notification_outbox_due ON notification_outbox (next_retry_at) WHERE status = 'PENDING';`

#### 37. `admin_audit_logs` *(Append-Only Governance Log)*
Immutable log of sensitive Operational Admin / Super-Admin actions (platform setting edits, global product edits, RBAC role changes, verification decisions).
- **Privilege Tier:** Append-Only (`SELECT, INSERT` only — **no `UPDATE`/`DELETE`**).
- **Columns:**
  - `id UUID PK DEFAULT gen_random_uuid()`
  - `admin_user_id UUID NOT NULL FK -> user_profiles(id)`
  - `admin_role TEXT NOT NULL CHECK (admin_role IN ('operational_admin', 'super_admin'))`
  - `action_type TEXT NOT NULL`
  - `target_entity_type TEXT NOT NULL`
  - `target_entity_id UUID NULL`
  - `before_json JSONB NULL`
  - `after_json JSONB NULL`
  - `reason TEXT NULL`
  - `created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`
- **Key Index:** `INDEX ix_admin_audit_logs_created ON admin_audit_logs (created_at DESC);`

---

## 5. Privilege, RLS & Migration Hardening Contract (`04` Sec 4.1)

Every Alembic migration creating these 37 tables must adhere strictly to the `NOBYPASSRLS` + `LOGIN` (`sabziwala_api_role`) defense-in-depth contract established in `04` Section 4.1:

1. **Zero Public Data API Exposure:**
   - `ENABLE ROW LEVEL SECURITY` on all 37 `public.*` tables.
   - `REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC, anon, authenticated;`
   - `REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM PUBLIC, anon, authenticated;`
   - `ALTER DEFAULT PRIVILEGES FOR ROLE <actual_migration_owner_role>` strips global `PUBLIC` function execution + `IN SCHEMA public` defaults for future tables, sequences, and functions.
2. **Table Grant & Policy Matrix for `sabziwala_api_role`:**

| Privilege Tier | Tables Covered | Granted SQL Privileges | Explicit RLS Policies (`TO sabziwala_api_role`) |
|---|---|---|---|
| **Standard Operational (No Hard Delete)** | `user_profiles`, `user_roles`, `cities`, `faisalabad_areas`, `marketplace_categories`, `seller_profiles`, `seller_verification_requests`, `seller_verification_documents`, `global_products`, `global_product_suggestions`, `seller_categories`, `seller_listings`, `orders`, `order_change_proposals`, `order_change_proposal_items`, `order_complaints`, `cod_discrepancies`, `reviews`, `scheduled_jobs`, `notification_outbox` | `SELECT, INSERT, UPDATE` | `FOR SELECT`, `FOR INSERT`, `FOR UPDATE` (`USING (true) WITH CHECK (true)`) |
| **Standard Operational (With Delete)** | `user_addresses`, `user_device_tokens`, `seller_opening_hours`, `seller_service_areas`, `carts`, `cart_items`, `order_monitor_states` | `SELECT, INSERT, UPDATE, DELETE` | `FOR ALL` (`USING (true) WITH CHECK (true)`) |
| **Evidence Append / Remove** | `dispute_evidence_files` | `SELECT, INSERT, DELETE` | `FOR SELECT`, `FOR INSERT`, `FOR DELETE` (`USING (true) WITH CHECK (true)`) |
| **Notification Read-State Only Update** | `notifications` | `SELECT, INSERT, UPDATE (is_read, read_at)` | `FOR SELECT`, `FOR INSERT`, `FOR UPDATE` (`USING (true) WITH CHECK (true)`) |
| **Snapshot Column-Restricted Update** | `order_item_snapshots` | `SELECT, INSERT, UPDATE (active_quantity, active_line_total_pkr, line_status, updated_at)` | `FOR SELECT`, `FOR INSERT`, `FOR UPDATE` (`USING (true) WITH CHECK (true)`) |
| **Moderation Expiry-Only Update** | `moderation_actions` | `SELECT, INSERT, UPDATE (is_active, lifted_by, lifted_at)` | `FOR SELECT`, `FOR INSERT`, `FOR UPDATE` (`USING (true) WITH CHECK (true)`) |
| **Append-Only Audit / Ledger** | `user_security_events`, `global_product_versions`, `stock_movements`, `order_status_history`, `admin_audit_logs` | `SELECT, INSERT` | `FOR SELECT`, `FOR INSERT` (`USING (true) WITH CHECK (true)`) |
| **Singleton Config** | `platform_settings` | `SELECT, UPDATE` | `FOR SELECT`, `FOR UPDATE` (`USING (true) WITH CHECK (true)`) |

3. **Dedicated Non-Login Trigger Owner Role & `SECURITY DEFINER` Hardening (`04` Sec 4.1):**
   ```sql
   DO $$
   BEGIN
       IF NOT EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'sabziwala_stock_lock_owner') THEN
           CREATE ROLE sabziwala_stock_lock_owner NOLOGIN NOINHERIT NOBYPASSRLS;
       END IF;
   END
   $$;

   REVOKE ALL ON SCHEMA public FROM sabziwala_stock_lock_owner;
   REVOKE ALL ON ALL TABLES IN SCHEMA public FROM sabziwala_stock_lock_owner;
   REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM sabziwala_stock_lock_owner;
   REVOKE ALL ON ALL FUNCTIONS IN SCHEMA public FROM sabziwala_stock_lock_owner;

   ALTER DEFAULT PRIVILEGES FOR ROLE sabziwala_stock_lock_owner REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;
   ALTER DEFAULT PRIVILEGES FOR ROLE sabziwala_stock_lock_owner IN SCHEMA public REVOKE ALL ON TABLES FROM PUBLIC, anon, authenticated;
   ALTER DEFAULT PRIVILEGES FOR ROLE sabziwala_stock_lock_owner IN SCHEMA public REVOKE ALL ON SEQUENCES FROM PUBLIC, anon, authenticated;
   ALTER DEFAULT PRIVILEGES FOR ROLE sabziwala_stock_lock_owner IN SCHEMA public REVOKE ALL ON FUNCTIONS FROM anon, authenticated;

   -- Narrowest runtime privileges required strictly for SELECT ... FOR UPDATE on public.stock_movements under RLS:
   GRANT USAGE ON SCHEMA public TO sabziwala_stock_lock_owner;
   GRANT SELECT, UPDATE ON public.stock_movements TO sabziwala_stock_lock_owner;

   CREATE POLICY pol_stock_movements_lock_owner_select
       ON public.stock_movements FOR SELECT TO sabziwala_stock_lock_owner
       USING (true);
   CREATE POLICY pol_stock_movements_lock_owner_update
       ON public.stock_movements FOR UPDATE TO sabziwala_stock_lock_owner
       USING (true) WITH CHECK (true);

   -- Migration Precondition & Ownership Transfer without inheriting sabziwala_stock_lock_owner table privileges:
   -- 1. Precondition: Verify CURRENT_USER does NOT already hold pre-existing membership in sabziwala_stock_lock_owner
   --    (critical on PostgreSQL 15 so the transient REVOKE below cannot accidentally strip pre-existing membership).
   -- 2. Temporarily grant CREATE on schema public solely for ALTER FUNCTION ... OWNER TO, then revoke CREATE immediately (keeping USAGE intact).
   -- 3. PG 16+ uses persistent WITH INHERIT FALSE membership (NEVER granted to sabziwala_api_role); PG 15 uses transient grant -> immediate REVOKE.
   DO $$
   DECLARE
       v_preexisting_member BOOLEAN;
   BEGIN
       v_preexisting_member := pg_catalog.pg_has_role(CURRENT_USER, 'sabziwala_stock_lock_owner', 'MEMBER');
       IF v_preexisting_member THEN
           RAISE EXCEPTION 'Migration precondition failed: role % already holds pre-existing membership in sabziwala_stock_lock_owner', CURRENT_USER;
       END IF;

       IF pg_catalog.current_setting('server_version_num')::int >= 160000 THEN
           EXECUTE pg_catalog.format(
               'GRANT sabziwala_stock_lock_owner TO %I WITH INHERIT FALSE',
               CURRENT_USER
           );
           GRANT USAGE, CREATE ON SCHEMA public TO sabziwala_stock_lock_owner;
           ALTER FUNCTION public.fn_validate_stock_movement_reversal()
               OWNER TO sabziwala_stock_lock_owner;
           REVOKE CREATE ON SCHEMA public FROM sabziwala_stock_lock_owner;
       ELSE
           EXECUTE pg_catalog.format(
               'GRANT sabziwala_stock_lock_owner TO %I',
               CURRENT_USER
           );
           GRANT USAGE, CREATE ON SCHEMA public TO sabziwala_stock_lock_owner;
           ALTER FUNCTION public.fn_validate_stock_movement_reversal()
               OWNER TO sabziwala_stock_lock_owner;
           REVOKE CREATE ON SCHEMA public FROM sabziwala_stock_lock_owner;
           EXECUTE pg_catalog.format(
               'REVOKE sabziwala_stock_lock_owner FROM %I',
               CURRENT_USER
           );
       END IF;
   END
   $$;

   REVOKE ALL ON FUNCTION public.fn_validate_stock_movement_reversal()
       FROM PUBLIC, anon, authenticated;
   GRANT EXECUTE ON FUNCTION public.fn_validate_stock_movement_reversal()
       TO sabziwala_api_role;
   ```

---

## 6. PII Retention & Account Anonymization Transaction Contract (`PBD-01`, `PTS-05`)

When any user (Customer, Seller, or Dual-Role Customer+Seller) triggers `POST /api/v1/account/deletion-request`, FastAPI executes the following single atomic database transaction (`Tx 1`) followed by external Auth/Storage cleanup:

1. **Atomic Row Locks & Blocking Gate Check:**
   - Lock `user_profiles WHERE id = :uid FOR UPDATE`.
   - If the user has a `seller_profiles` row, lock `seller_profiles WHERE user_id = :uid FOR UPDATE` in the same transaction (prevents any concurrent order placement, acceptance, or dispute filing during deletion).
   - Check `orders` where `(customer_id = :uid OR seller_id = :seller_id)` for any row with:
     - `order_status NOT IN ('COMPLETED', 'REJECTED', 'EXPIRED_NO_RESPONSE', 'CANCELLED', 'FAILED_HANDOVER')`, OR
     - `complaint_open = TRUE`, OR
     - `payment_status IN ('DISCREPANCY_REPORTED', 'UNDER_ADMIN_INVESTIGATION')`.
   - If any blocking row exists, **roll back** and return `409 Conflict` (`DELETION_BLOCKED_ACTIVE_ORDERS_OR_DISPUTES`) listing the blocking order/dispute IDs (`AC-1.3`).
2. **Customer & Shared Account Anonymization (Inside Same Transaction):**
   - Revoke all active `user_roles` (`revoked_at = NOW()`).
   - Deactivate all `user_device_tokens` (`is_active = FALSE`).
   - Delete any active customer cart (`DELETE FROM carts WHERE customer_id = :uid`).
   - Soft-delete and scrub saved `user_addresses`: `street_address = '[REDACTED]'`, `landmark = NULL`, `lat = NULL`, `lng = NULL`, `is_default = FALSE`, `deleted_at = COALESCE(deleted_at, NOW())`, `anonymized_at = NOW()`.
   - Anonymize `user_profiles`: `full_name = 'Deleted User'`, `email = NULL`, `contact_phone = NULL`, `deleted_at = NOW()`, `anonymized_at = NOW()`.
   - Scrub PII on closed customer `orders` (`WHERE customer_id = :uid`): `customer_contact_phone = NULL`, and scrub street/coordinates inside `delivery_address_snapshot = '{"anonymized": true}'::jsonb` while preserving `city_id`, `delivery_area_id`, `order_item_snapshots`, `stock_movements`, and COD payment totals.
3. **Seller PII Anonymization & Shop Deactivation (Inside Same Transaction, If `seller_profiles` Exists):**
   - Anonymize and deactivate `seller_profiles` (satisfying `chk_seller_profiles_pii_active`):
     - `owner_full_name = NULL`, `contact_phone = NULL`, `shop_address = NULL`, `lat = NULL`, `lng = NULL`
     - `is_manually_open = FALSE`, `verification_status = 'SUSPENDED'`, `deleted_at = NOW()`, `anonymized_at = NOW()`
     - Retain `shop_name_en` / `shop_name_ur` strictly as the historical storefront label on closed customer receipts.
   - Soft-delete all shop listings and shop categories (`UPDATE seller_listings SET seller_is_available = FALSE, deleted_at = COALESCE(deleted_at, NOW()) WHERE seller_id = :seller_id`; `UPDATE seller_categories SET is_active = FALSE, deleted_at = COALESCE(deleted_at, NOW()) WHERE seller_id = :seller_id`).
   - Remove schedule/coverage rows (`DELETE FROM seller_opening_hours WHERE seller_id = :seller_id`; `DELETE FROM seller_service_areas WHERE seller_id = :seller_id`) and clear any stale customer carts pointing to this seller (`DELETE FROM carts WHERE seller_id = :seller_id`).
   - Supersede any pending verification requests (`UPDATE seller_verification_requests SET status = 'SUPERSEDED' WHERE seller_id = :seller_id AND status = 'PENDING'`).
   - Log `'ACCOUNT_ANONYMIZED'` in `user_security_events` and commit `Tx 1`.
4. **Post-Commit Auth & Private Storage Cleanup (Idempotent):**
   - Disable/delete the user login in `Supabase Auth` via Admin SDK (`SUPABASE_SERVICE_ROLE_KEY`).
   - Delete seller verification document files (`seller_verification_documents.storage_path`) from the private `verification-docs` Supabase Storage bucket (retaining `dispute-evidence` linked to historical closed disputes only if still within audit window).

---

## 7. Requirements & Decision Traceability

| ID / Rule | Covered By Schema Tables & Constraints |
|---|---|
| `D-04`, `D-25`, `D-27`, `PTS-01`, `PTS-05` | `user_profiles`, `user_roles`, `user_security_events`, `admin_audit_logs`, Sec 5 `NOBYPASSRLS` privilege matrix |
| `D-02`, `D-12`, `D-30`, `PTS-04` | `cities`, `faisalabad_areas`, `user_addresses`, `seller_profiles`, `seller_service_areas`, `platform_settings` |
| `D-05`, `D-06`, `D-22`, `D-23`, `PBD-04`, `PTS-10` | `marketplace_categories`, `seller_categories`, `global_products`, `global_product_versions`, `global_product_suggestions`, `seller_listings` (generated normalized pricing, soft-delete, `pg_trgm`) |
| `D-07`, `JRN-01` | `carts` (`UNIQUE(customer_id)`), `cart_items` (composite FKs `(cart_id, seller_id)` & `(listing_id, seller_id)`) |
| `D-08`, `D-09`, `OP-05`, `PBD-05`, `PTS-08` | `seller_listings` (`seller_is_available` vs `stock_mode`/`stock_qty`), `stock_movements` (4 partial unique indexes + `reversed_movement_id`), `order_item_snapshots` |
| `D-14`–`D-17`, `D-19`, `D-20`, `OP-01`–`OP-08`, `PBD-06`–`PBD-16` | `orders` (`16×7×7` matrix `CHECK`, `idempotency_key`, `pickup_code`, `0%` fee placeholders), `order_change_proposals`, `order_change_proposal_items`, `order_status_history`, `scheduled_jobs`, `order_monitor_states` |
| `D-10`, `D-18`, `D-26`, `OP-09`, `PBD-13`, `PBD-17`, `PBD-18`, `PTS-06` | `seller_verification_requests`, `seller_verification_documents`, `order_complaints`, `cod_discrepancies`, `dispute_evidence_files`, `reviews`, `moderation_actions` |
| `D-24`, `PTS-03` | `user_device_tokens`, `notifications`, `notification_outbox` |

---

## 8. Approval Status & Pre-Lock Verification Checklist

- **Approval Status:** `APPROVED` — **Design Complete — Runtime Integration Tests Pending Migration Execution**.
- **Tracked Pending Gate (Do Not Waive):** Execute all **6 integration-test categories** in Section 4 #24 against a live PostgreSQL 16 (and PostgreSQL 15 if targeted) migration connected strictly as `sabziwala_api_role`, including verifying the migration precondition and `pg_stat_activity` `FOR UPDATE` lock wait on concurrent reversals, before production release.
- **Next Step:** Produce **`docs/06_API_SPECIFICATIONS.md`** directly from locked `04` (`v2.8`) and `05` (`v1.6`).
- **File Location:** `docs/05_DATABASE_ERD.md`
