# 04_TECHNICAL_ARCHITECTURE.md — Sabzi Wala Technical Architecture & Engineering Blueprint

**Document Version:** 2.9 (Targeted Erratum `ADR-TIMER-LOCK-01`: Section 4.6 Timer Lock-Order Alignment — Unlocked `Tx 0` Discovery → `orders FOR UPDATE` → `scheduled_jobs FOR UPDATE`; builds on locked `v2.8`)  
**Status:** `APPROVED (v2.8 Baseline) + Erratum v2.9 (Section 4.6 Technically Accepted)` *(Reviewed and accepted alongside API `v1.4` Sections 3.1 & 11.1)*  
**Built From:**
- `docs/00_EXECUTIVE_BRIEF.md` (Executive project brief)
- `docs/02_USER_JOURNEYS_AND_ORDER_LIFECYCLE.md` (Order state machines & 13-entry timer register)
- `docs/03_PRD_AND_MVP.md` (Product requirements & MVP rules)
- *Archived Early Decisions:* `docs/_archive/00_DISCOVERY_BASELINE.md`, `docs/_archive/01_MASTER_PRODUCT_RULEBOOK.md`, `docs/_archive/01a_PBD_RESOLUTIONS.md`

> **Cross-Document Alignment Note:** This approved baseline enforces **ONE unified Flutter mobile application** (with role-gated Customer Mode and Seller Mode) and **SQL Haversine discovery for FYP** (PostGIS polygons deferred to Phase 2). `00_EXECUTIVE_BRIEF.md`, `02_USER_JOURNEYS_AND_ORDER_LIFECYCLE.md`, and `03_PRD_AND_MVP.md` have been synced accordingly.

---

## 1. Plain-English Technical Glossary

- **FastAPI (Python Backend Server):** The central API server enforcing business rules, authentication, authorization, atomic stock locks, and background workers. Clients never write directly to database tables.
- **SQLAlchemy (Async) + `asyncpg`:** Python async ORM and PostgreSQL driver connecting through Supabase's **Supavisor** transaction pooler (port `6543`).
- **JWT (JSON Web Token):** Signed login token issued by `Supabase Auth` and verified by FastAPI on every protected request.
- **RBAC (Role-Based Access Control):** Authoritative permission checks against PostgreSQL `user_roles` (`customer`, `seller`, `operational_admin`, `super_admin`).
- **RLS (Row-Level Security):** PostgreSQL table-level/row-level policy mechanism. Here, `GRANT`/`REVOKE` plus `NOBYPASSRLS` restrict `sabziwala_api_role` to authorized backend tables while FastAPI enforces per-user row ownership.
- **Transactional Outbox:** Saving a durable notification task in the exact same database transaction as the order update so worker crashes cannot lose pending push alerts (with at-least-once FCM dispatch and client deduplication).
- **Idempotency (`Idempotency-Key`):** Lock-guarded duplicate-request protection ensuring unstable 3G/4G retries never double-create orders or double-restore stock.

---

## 2. System Architecture & Trust Boundaries

The system uses **one unified Flutter mobile application** (Customer Mode + Seller Mode), a **separate React Admin Web Dashboard**, a **Python FastAPI backend** (including its in-process background worker for timers and the notification outbox), **Supabase** (`Auth`, `PostgreSQL`, `Storage`), and **Firebase Cloud Messaging (FCM)**.

```mermaid
flowchart TB
    subgraph TrustClient ["Untrusted Client Layer (Holds Public SUPABASE_ANON_KEY Only)"]
        FlutterApp["Single Sabzi Wala Flutter App (Android / iOS)<br/>• Guest Browsing + Customer Mode<br/>• Seller Mode (Role-Gated)<br/>• In-App UI Mode Switcher (EN / UR RTL)"]
        AdminWeb["Separate React Admin Web Dashboard<br/>(Operational Admin & Super-Admin)"]
    end

    subgraph TrustBackend ["Trusted Server Security Boundary (Server Env Holds All Secrets)"]
        FastAPI["Python FastAPI Backend (uvicorn ASGI)<br/>• Independent JWT + DB RBAC + Ownership Verification<br/>• Atomic 3-Order Cap, State Machine & Stock Engine<br/>• Haversine Discovery, Ranking & Rate Limiting<br/>• Signed Storage URL Broker"]
        Worker["Background Worker (Single Logical Executor)<br/>• 5–10s Timer Poller (Unlocked Tx 0 Discovery, orders → scheduled_jobs)<br/>• 2–5s Notification Outbox Dispatcher (At-Least-Once FCM + Retries)<br/>• 60s Monitoring Sweep (pg_try_advisory_xact_lock)"]
    end

    subgraph TrustData ["Managed Data & Cloud Services"]
        SupaAuth["Supabase Auth + Custom SMTP<br/>(Email/Password, Confirmation, Reset)"]
        SupaPG["Supabase PostgreSQL (Supavisor Pooler :6543)<br/>• sabziwala_api_role (LOGIN, NOBYPASSRLS, table-scoped policies)<br/>• anon/authenticated revoked on backend tables<br/>• Outbox, Scheduled Jobs, Stock Movements, Audit Logs"]
        SupaStore["Supabase Storage<br/>• Public: product-images<br/>• Private: verification-docs, dispute-evidence"]
        FCM["Firebase Cloud Messaging (FCM)<br/>(Best-Effort At-Least-Once Push Wakeup)"]
    end

    subgraph Future ["Future Expansion (Not Active FYP Dependencies)"]
        VoiceSvc["Future Urdu Voice Assistant (Phase 2)<br/>(Authenticated read-only catalogue + proposed cart)"]
        RiderApp["Future Platform Rider Interface (Post-Launch)<br/>(Plugs into decoupled Delivery Status)"]
    end

    FlutterApp <-->|"HTTPS REST + JWT<br/>(10–15s Active Polling + FCM Wakeup)"| FastAPI
    AdminWeb <-->|"HTTPS REST + JWT<br/>(Polling)"| FastAPI

    FastAPI -.->|"Public JWKS Fetch (Cached ES256/RS256)<br/>Independent JWT Verification (No Service Role Key)"| SupaAuth
    FastAPI <-->|"Supabase Admin SDK (Service Role Key)<br/>Privileged Auth Admin Ops Only"| SupaAuth
    FastAPI <-->|"SQLAlchemy + asyncpg (:6543)<br/>sabziwala_api_role (LOGIN, NOBYPASSRLS)"| SupaPG
    Worker <-->|"Atomic Txns, Outbox & Advisory Locks<br/>sabziwala_api_role"| SupaPG
    FastAPI <-->|"Supabase Storage SDK (Service Role Key)<br/>Private Bucket 5-Min Signed URLs"| SupaStore
    Worker -->|"At-Least-Once Push Dispatch<br/>(notification_id + target_role + route)"| FCM
    FCM -.->|"Push Wakeup (Client Deduped)"| FlutterApp

    VoiceSvc <-.->|"Future Read-Only Catalogue Seam"| FastAPI
    RiderApp -.->|"Future Delivery Updates"| FastAPI
```

---

## 3. Practical FYP Implementation Scope & Classification

The **complete designed lifecycle** (all 16 `Order Status` states, 7 `Payment Status` states, 7 `Delivery Status` states, and the 13-entry Timer/Monitor register) is preserved in the architecture and schema design. To stay realistic for a solo developer with AI-assisted tooling, implementation is phased into three strict tiers **without deferring transaction integrity, authorization, stock safety, or essential cancellation correctness**:

| Tier | Features & Workflows Included |
|---|---|
| **A. FYP Mandatory** *(Essential, Complete & Demonstrable)* | • **Single Flutter App + Auth:** Email/Password via Supabase Auth, DB `user_roles`, role-gated navigation & in-app Customer/Seller mode switch, secure `super_admin` CLI bootstrap + `operational_admin` creation, session persistence.<br/>• **Location & Discovery (Haversine):** Curated `faisalabad_areas` (`centroid_lat`/`centroid_lng`), manual selection + `3 km` GPS snap, seller service areas + optional radius, Pickup (`10 km` default + city-wide toggle), deterministic Open-first nearest-first sorting.<br/>• **Shop & Catalogue:** Seller verification onboarding & Admin approval, 4 availability controls, preloaded common vegetables + custom seller items, standard/custom units, normalized linked-unit price comparison, soft-delete, immutable `order_item_snapshots`, dual inventory (`NUMERICAL` + `TOGGLE`) with strict separation of `seller_is_available` vs `stock_qty`.<br/>• **Cart, Checkout & Core Order Lifecycle:** 1-seller cart + guest-to-auth merge, Immediate Delivery & Pickup COD orders, atomic max-3 `PLACED` cap, `Idempotency-Key`, rate limiting, `15m` Seller Accept (`OP-01`) with atomic `ORDER BY id ASC FOR UPDATE` stock reservation / Reject / `EXPIRED_NO_RESPONSE`, `PREPARING` → `READY_FOR_PICKUP` / `OUT_FOR_DELIVERY` → single-screen handover + cash confirm (`DELIVERED_PENDING_CONFIRM`) → `COMPLETED` + `2h` `OP-06` issue window + `2h` phone privacy.<br/>• **Essential Cancellations & Stock Safety:** Free customer pre-prep cancel (`OP-02`), seller emergency cancel (idempotent stock restoration), prep-stage cancel (`5m` seller → `15m` Admin escalation `OP-03`), unavailable-item handling (`OP-05` *"Ask me first"* `10m`, *"Remove & deliver rest"*, *"Cancel entire order"* + `SEL_OUT_OF_STOCK` shortfall handling).<br/>• **Notifications & Essential Admin:** Transactional `notifications` + `notification_outbox` + FCM + 10–15s foreground polling; React Admin Dashboard for verification, listing/review moderation, prep-cancel escalations, COD discrepancy/complaint verdicts, verified reviews (locked while `complaint_open = true`). |
| **B. FYP Stretch** *(Implemented Only After Mandatory Core Is Stable)* | • **Scheduled Orders:** `Today + Tomorrow` 1-hour slots, `60-min` cutoff, next-opening `OP-01` offset.<br/>• **Secondary Order Transitions:** Pre-prep post-reservation order modifications (`MODIFICATION_REQUESTED`, `10m` `D-20`, including explicit inventory adjustment transactions & `stock_movements` deltas), dispatch interception (`DISPATCH_INTERCEPT_REQUESTED`, `5m` `OP-04`), missed delivery slot (`MISSED_SLOT_REVISED_ETA`, `15m` `OP-07` + max 1 re-flag), packed-pickup cancel (`READY_FOR_PICKUP` → `PREP_CANCEL_REQUESTED`), and automated 3-failed-handover 30-day review flagging (`OP-09`).<br/>• **Monitoring & UI Polish:** 60s periodic sweep stuck-order Admin tabs (`Accepted > 30m`, etc.), full `global_product_versions` side-by-side diff UI, full composite shop ranking (`40/35/25`), full Urdu RTL layout polish (bilingual strings kept from day one). |
| **C. Commercial Phase 2** *(Preserved in Design, Post-FYP)* | • **GIS Polygon Boundaries:** Upgrade from Haversine centroids to PostGIS `boundary_polygon` (`ST_Covers`) once verified Faisalabad polygon shapefiles are sourced.<br/>• **Phase 2 Reliability & Operations:** Adding Admin-upheld complaint/handover penalties into `ReliabilityScore` (logged at MVP, weighted in Phase 2), paid always-on multi-worker backend + Supabase Pro + paid verified-domain SMTP.<br/>• **Commercial Extensions:** Bulk CSV seller importer, post-packing exact-weight billing, `pickup_code` PIN activation (nullable column kept), separated Urdu Voice Assistant (`GET /voice-catalogue` seam), Platform Rider App (decoupled `Delivery Status`), commission rates > 0%, online payment gateways, multi-city rollout. |

---

## 4. Technical Architecture & Mandatory Corrections (`PTS-01` to `PTS-10`)

### 4.1 Database Login Role, Grants & `NOBYPASSRLS` Security Model (`PTS-05`)

Per PostgreSQL and Supabase security mechanics, Row-Level Security (`RLS`) alone does **not** revoke existing table privileges (`GRANT`), and `postgres` / `BYPASSRLS` roles skip RLS completely. This architecture uses a **two-layer defense-in-depth model**:

1. **Dedicated Backend Role (`LOGIN` + `NOBYPASSRLS`):**
   - FastAPI and the background worker connect using a dedicated, non-superuser role provisioned outside version control:
     ```sql
     CREATE ROLE sabziwala_api_role
     WITH LOGIN PASSWORD '<secret_stored_outside_git>'
     NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
     ```
   - **Chosen RLS Model (`NOBYPASSRLS`):** `sabziwala_api_role` is explicitly `NOBYPASSRLS`. Even if a future query or migration accidentally targets an unintended table (such as `auth.*` or a future restricted table), PostgreSQL blocks access unless an explicit RLS policy allows `sabziwala_api_role`.
2. **Revoking Public Data API Privileges (`anon` and `authenticated`):**
   - Because all client reads/writes go strictly through FastAPI (zero direct client-to-Supabase Data API/PostgREST access is required), explicitly strip default grants and enable RLS on every `public.*` table:
     ```sql
     ALTER TABLE public.<table_name> ENABLE ROW LEVEL SECURITY;
     REVOKE ALL ON TABLE public.<table_name> FROM PUBLIC, anon, authenticated;
     REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM PUBLIC, anon, authenticated;
     ```
   - Zero Data API table grants are given to `anon` or `authenticated`. (If a future read-only public endpoint ever uses Supabase Data API directly, only explicit `GRANT SELECT` + a narrow RLS policy will be added then.)
   - **Hardening Existing & Future Functions in `public`:** Because PostgreSQL grants `EXECUTE` on newly created functions to `PUBLIC` via a **global** default (and a schema-scoped `IN SCHEMA public` rule does **not** remove that global `PUBLIC` default), migrations must harden both existing application functions and future defaults using the **actual function-owner / migration role** (`FOR ROLE <actual_migration_owner_role>`, without assuming `postgres` or `supabase_admin`):
     ```sql
     -- 1. Existing app-owned functions in public (skip Supabase-managed extension/system functions):
     REVOKE ALL ON FUNCTION public.<app_function_signature> FROM PUBLIC, anon, authenticated;
     GRANT EXECUTE ON FUNCTION public.<app_function_signature> TO sabziwala_api_role; -- Only where genuinely required

     -- 2. Future functions — MUST omit IN SCHEMA to strip PostgreSQL's global PUBLIC default EXECUTE:
     ALTER DEFAULT PRIVILEGES FOR ROLE <actual_migration_owner_role>
     REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;

     -- 3. Future functions in public schema — strip schema-level EXECUTE from anon/authenticated:
     ALTER DEFAULT PRIVILEGES FOR ROLE <actual_migration_owner_role> IN SCHEMA public
     REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC, anon, authenticated;
     ```
     Never blindly revoke privileges required by Supabase-managed extensions or trusted internal services; explicitly grant `EXECUTE` back only to trusted roles (`sabziwala_api_role`) or specific functions that genuinely require it.
   - **Hardening Default Privileges for Future Tables & Sequences in `public`:** Provisioning and migration scripts must also protect **future** tables and sequences—not only existing objects—by altering default privileges specifically for the **actual migration / object-owner role** (`FOR ROLE <actual_migration_owner_role>`) rather than assuming a hardcoded role name:
     ```sql
     ALTER DEFAULT PRIVILEGES FOR ROLE <actual_migration_owner_role> IN SCHEMA public
     REVOKE ALL ON TABLES FROM PUBLIC, anon, authenticated;
     ALTER DEFAULT PRIVILEGES FOR ROLE <actual_migration_owner_role> IN SCHEMA public
     REVOKE ALL ON SEQUENCES FROM PUBLIC, anon, authenticated;
     ```
     Every migration creating new backend-managed tables must enable RLS (`ENABLE ROW LEVEL SECURITY`), apply the explicit `sabziwala_api_role` grants and `TO sabziwala_api_role` policies, and verify effective privileges (`information_schema.role_table_grants`, `information_schema.routine_privileges`, `\dp`, `\df+`) on newly created objects to confirm zero unintended `PUBLIC`, `anon`, or `authenticated` exposure.
3. **Minimum Grants & Explicit RLS Policies for `sabziwala_api_role`:**
   - **Schema & Sequences:**
     ```sql
     GRANT USAGE ON SCHEMA public TO sabziwala_api_role; -- No CREATE/DDL rights
     GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO sabziwala_api_role;
     ```
   - **Per-Table Least-Privilege Grants:**
     - Standard operational tables (`user_profiles`, `seller_profiles`, `seller_listings`, `orders`, `scheduled_jobs`, `notification_outbox`, `notifications`, `reviews`, `complaints`, etc.): `GRANT SELECT, INSERT, UPDATE, DELETE` (or omit `DELETE` where soft-delete only is enforced).
     - Append-only audit/snapshot tables (`order_status_history`, `order_item_snapshots`, `stock_movements`, `global_product_versions`, `user_security_events`): `GRANT SELECT, INSERT` only (**no `UPDATE` or `DELETE` grants**).
     - Config table (`platform_settings`): `GRANT SELECT, UPDATE` only.
   - **Explicit Backend-Role RLS Policies (Table-Level Boundary Only):** Every backend-managed table in `public.*` defines an explicit policy scoped `TO sabziwala_api_role`, e.g.:
     ```sql
     CREATE POLICY api_role_policy ON public.<table_name>
     FOR ALL TO sabziwala_api_role
     USING (true)
     WITH CHECK (true);
     ```
     *(Append-only tables define `FOR SELECT` and `FOR INSERT` policies only, matching their restricted grants.)*
   - **Scope of `USING (true)` / `WITH CHECK (true)`:** These policies allow `sabziwala_api_role` to access all rows inside the explicitly granted, policy-enabled backend tables. **They do NOT independently enforce customer-level or seller-level row isolation, and must not be described as per-user row-level isolation.** Rather, RLS + `GRANT`/`REVOKE` restrict `sabziwala_api_role` to authorized backend tables (and keep `anon`/`authenticated` completely blocked).
4. **Supavisor Transaction Pooler Username Format & `asyncpg` Compatibility:**
   - Per current Supabase Supavisor documentation, connecting as a custom PostgreSQL role through the shared transaction pooler (port **`6543`**) requires appending the Supabase project reference ID to the username:
     ```text
     postgresql+asyncpg://sabziwala_api_role.<PROJECT_REF>:<url_encoded_password>@aws-0-<region>.pooler.supabase.com:6543/postgres?prepared_statement_cache_size=0
     ```
   - **SQLAlchemy vs. `asyncpg` Prepared-Statement Caches (`prepared_statement_cache_size=0` AND `statement_cache_size=0`):** These two caches are completely independent, and **disabling one does NOT automatically disable the other**—both must be disabled for shared Supavisor transaction-mode pooling on port `6543`:
     - **`prepared_statement_cache_size=0`** disables **SQLAlchemy's `asyncpg` dialect cache** and belongs in the **SQLAlchemy URL query parameters** (or an explicit SQLAlchemy engine dialect argument)—not inside `asyncpg` driver `connect_args`.
     - **`statement_cache_size=0`** disables **the underlying `asyncpg` driver's statement cache** and belongs in **`connect_args`**.
     - Using `NullPool` (or adjusting pool sizing) does **not** by itself disable either cache or make prepared statements compatible with Supavisor transaction pooling.
     ```python
     engine = create_async_engine(
         "postgresql+asyncpg://sabziwala_api_role.<PROJECT_REF>:<url_encoded_password>@aws-0-<region>.pooler.supabase.com:6543/postgres?prepared_statement_cache_size=0",
         connect_args={"statement_cache_size": 0},
     )
     ```
   - **Credential Provisioning & Zero Client Exposure:** `sabziwala_api_role` and its password are created once during initial database provisioning via SQL run by the project owner, and the connection string is stored strictly in server runtime environment variables (`.env` in `.gitignore` locally; platform secret manager in cloud). **`sabziwala_api_role` remains the sole SQLAlchemy database connection role for all application and worker queries—never replaced by the Supabase `service_role` identity.** **No mobile or web client ever receives backend database credentials or Supabase `service_role` secrets.**
5. **Separated Authentication, Privileged Operations & FastAPI Authorization Boundary:**
   - **Independent User JWT Verification (Non-Privileged):** FastAPI verifies incoming Supabase user access tokens on every protected request **without** using `SUPABASE_SERVICE_ROLE_KEY`:
     - *Preferred Approach — Asymmetric Signing (Modern Supabase Default, ES256/RS256):* Fetch and cache the project's public signing keys locally from Supabase's **JWKS endpoint** (`https://<PROJECT_REF>.supabase.co/auth/v1/.well-known/jwks.json`) using a standard JWT library (`PyJWT`), validating signature, `exp` (expiry), `iss` (issuer), `aud` (audience), and `sub` (user UUID).
     - *Legacy Symmetric Signing Fallback (HS256, if still active):* **Sharing the legacy symmetric signing secret (`SUPABASE_JWT_SECRET`) with FastAPI for local verification is NOT recommended.** If legacy HS256 signing remains active on a project, validate the bearer token via Supabase Auth's **`GET /auth/v1/user`** endpoint using the project's **publishable/anon API key** (`apikey: SUPABASE_ANON_KEY`) and the caller's `Authorization: Bearer <access_token>` header—keeping `SUPABASE_SERVICE_ROLE_KEY` completely separate from ordinary user token verification.
   - **Privileged Supabase Operations (`SUPABASE_SERVICE_ROLE_KEY` — Strictly Scoped):** Stored exclusively in backend server environment variables, never shipped in Flutter or React browser bundles, and **never used as a general-purpose substitute for ordinary user token verification**. Used strictly for operations requiring elevated Supabase permissions:
     - Administrative Auth user management via Supabase Admin SDK (e.g., `super_admin` creating/revoking `operational_admin` accounts).
     - Private Supabase Storage operations (generating 5-minute signed URLs for `verification-docs` and `dispute-evidence`).
   - **FastAPI Per-User Authorization Boundary:** Because PostgreSQL RLS policies on `sabziwala_api_role` only gate which tables the backend role may access, **FastAPI is the authoritative enforcement layer for per-user authorization on every protected endpoint**:
     - Query authoritative roles and restrictions from PostgreSQL (`user_roles`, `user_profiles`, `seller_profiles`)—never trust user-editable `user_metadata`.
     - Enforce explicit resource ownership and role permissions (`order.customer_id == user.id`, `order.seller_id == seller.id`, `operational_admin` vs. `super_admin` matrix).

### 4.2 Unified Flutter App Auth, In-App Mode Switching & Super-Admin Bootstrap (`PTS-01`)
- **One Flutter Application (`com.sabziwala.app`):**
  - Guest browsing, Customer Mode, and Seller Mode live inside **one Flutter codebase**.
  - After Email/Password sign-in via `Supabase Auth`, FastAPI verifies the user's access token (preferring cached public JWKS verification, or `/auth/v1/user` if legacy HS256 is active) and `GET /api/v1/auth/me` returns active DB roles and `seller_status` (`NONE`, `PENDING_VERIFICATION`, `VERIFIED_ACTIVE`, `ON_HOLD`, `SUSPENDED`).
  - **UI Role Switching Never Changes Server Authorization:** Tapping **"Switch to Seller Mode"** / **"Switch to Customer Mode"** inside the Flutter drawer only changes the local UI navigation tree. Every API endpoint independently validates the caller's JWT, DB role, `seller_status`, and resource ownership (`customer_id` vs. `seller_id`), so sending a Seller API request from a Customer-only account always fails with `403 Forbidden`.
  - **Session Persistence:** Refresh tokens are stored in `flutter_secure_storage` (iOS Keychain / Android EncryptedSharedPreferences) and remembered email in local preferences; zero plaintext passwords are stored.
  - **Separate Admin Web:** `operational_admin` and `super_admin` authenticate exclusively via the separate **React Admin Web Dashboard** (admin UIs are excluded from the mobile app).
- **Email Confirmation, Password Reset & Custom SMTP Caveat:**
  - Email confirmation (`ON`) and password reset run through `Supabase Auth` with custom SMTP (e.g., Brevo/Resend free tier) to avoid Supabase's built-in sender cap.
  - **Free-Tier Realism:** Free SMTP tiers impose daily limits (~100–300 emails/day), have no delivery SLA, and risk spam filtering on unverified sender domains. Suitable for FYP dev/demo if tested beforehand; commercial launch requires a verified domain and paid SMTP tier.
- **Super-Admin Bootstrap & Admin Provisioning:**
  - Public `/auth/signup` assigns `customer` only and can never grant admin roles.
  - **Initial Super-Admin Bootstrap:** Provisioned once via a developer-run backend CLI/migration script (`scripts/seed_super_admin.py` reading a protected bootstrap email/UUID from server env—never an open HTTP endpoint).
  - Subsequent `operational_admin` accounts are created/revoked exclusively by `super_admin` via `POST /api/v1/admin/users` (Supabase Admin SDK + PostgreSQL `user_roles`).

### 4.3 Stock Separation, Atomic Reservation & Idempotent Restoration (`PTS-08`)
- **Strict 3-Concept Separation (`seller_listings`):**
  1. **`seller_is_available` (`BOOLEAN NOT NULL DEFAULT TRUE`):** Seller-controlled manual availability flag. **Automatic stock restoration must NEVER overwrite `seller_is_available`.**
  2. **`stock_mode` (`NUMERICAL` | `TOGGLE`) & `stock_qty` (`NUMERIC(10,3)` NULL for `TOGGLE`, `>= 0` for `NUMERICAL`):**
     - `TOGGLE`: No stock reservation or restoration; relies solely on `seller_is_available`.
     - `NUMERICAL`: Decremented on Seller Accept; if `stock_qty` reaches `0`, only `stock_qty` becomes `0` (`seller_is_available` stays untouched).
  3. **Derived Effective Availability (Computed in Queries/Serializers):**
     - `TOGGLE`: `deleted_at IS NULL AND seller_is_available = TRUE`
     - `NUMERICAL`: `deleted_at IS NULL AND seller_is_available = TRUE AND stock_qty > 0`
     - *Result:* If a seller manually turns a listing off (`seller_is_available = FALSE`) and an already-accepted order later cancels and restores `+3 kg`, `stock_qty` increases safely while `seller_is_available` remains `FALSE`, preventing accidental reactivation.
- **Corrected PostgreSQL Locking Syntax & Exactly-Once Stock Movements:**
  - Standard PostgreSQL clause order puts `ORDER BY` before `FOR UPDATE`:
    ```sql
    -- Reserve stock atomically at Seller Accept (PLACED -> ACCEPTED)
    SELECT id, stock_mode, stock_qty, seller_is_available
    FROM seller_listings
    WHERE id = ANY(:listing_ids)
      AND seller_id = :seller_id
      AND deleted_at IS NULL
    ORDER BY id ASC
    FOR UPDATE;
    ```
  - **Stock-Mode Change Lock While Numerical Reservations Are Unresolved:**
    - **Rule:** A seller **cannot change `stock_mode`** (`NUMERICAL` ↔ `TOGGLE`) on a listing while that listing has any **unresolved numerical reservations**. Doing so keeps the single-column `NUMERICAL`/`TOGGLE` schema invariant exact with zero hidden inventory fields or secondary inventory systems.
    - **Definition of Unresolved Reservation:** Any active **`RESERVE` or `RESERVE_ADJUST`** record (`sm.movement_type IN ('RESERVE', 'RESERVE_ADJUST')`) for that `listing_id` that has **not yet been reversed** (`NOT EXISTS (SELECT 1 FROM stock_movements r WHERE r.reversed_movement_id = sm.id)`) and whose parent order (`orders.stock_reserved_at IS NOT NULL`) has **neither completed handover nor restored its reserved stock** (`orders.stock_restored_at IS NULL AND orders.order_status NOT IN ('DELIVERED_PENDING_CONFIRM', 'COMPLETED')`, covering active post-accept states such as `ACCEPTED`, `PREPARING`, `READY_FOR_PICKUP`, `OUT_FOR_DELIVERY`, `PREP_CANCEL_REQUESTED`, `DISPATCH_INTERCEPT_REQUESTED`, `MISSED_SLOT_REVISED_ETA`, and uncancelled `FAILED_HANDOVER`). *(This correctly includes items added post-accept via `RESERVE_ADJUST` and correctly unlocks listings whose reservation was already reversed via `RESTORE_ADJUST`.)*
    - **Enforcement & Recovery:** `PATCH /listings/{id}` changing `stock_mode` locks the `seller_listings` row (`FOR UPDATE`), runs that `NOT EXISTS` check for any unresolved `RESERVE`/`RESERVE_ADJUST` row, and rejects with `409 Conflict` (`UNRESOLVED_RESERVATIONS_EXIST`) until all affected orders are completed or cancelled/restored (sellers can toggle `seller_is_available = FALSE` anytime to pause new orders while existing orders finish). Once zero unresolved reservations remain for that listing, `stock_mode` changes are permitted (`TOGGLE` sets `stock_qty = NULL`; `NUMERICAL` requires a non-negative `stock_qty`).
  - **One Snapshot Row Per Listing Per Order & Historical `stock_movements` Ledger:**
    - `order_item_snapshots` enforces **`UNIQUE (order_id, listing_id)`** (one aggregated snapshot line per listing within a single order), freezing the original `quantity`, `unit`, item name, and price at placement.
    - `orders` stores `stock_reserved_at` and `stock_restored_at`, backed by an append-only **`stock_movements`** ledger recording exact historical deltas:
      - Required columns: `id` (`UUID` PK), `order_id` (`UUID` FK), `listing_id` (`UUID` FK), `order_item_snapshot_id` (`UUID` FK → `order_item_snapshots.id`, preserving original ordered quantity & unit), `movement_type` (`RESERVE` | `RESTORE` — plus `RESERVE_ADJUST` / `RESTORE_ADJUST` in FYP Stretch post-reservation modifications), `operation_id` (`UUID NULL`, **required `NOT NULL` for `RESERVE_ADJUST` and `RESTORE_ADJUST`** via `CHECK` to identify each distinct adjustment operation idempotently, with `RESTORE_ADJUST.operation_id` matching its target `RESERVE_ADJUST.operation_id`), `quantity_delta` (`NUMERIC(10,3) NOT NULL`, negative on reserve e.g. `-2.000`, positive on restore e.g. `+2.000`; `CHECK (quantity_delta <> 0)`), `reversed_movement_id` (`UUID NULL` FK → `stock_movements.id`, `NULL` on `RESERVE`/`RESERVE_ADJUST` and **`NOT NULL` pointing to the exact `RESERVE`/`RESERVE_ADJUST` row being reversed on every `RESTORE`/`RESTORE_ADJUST`**), and `created_at` (`TIMESTAMPTZ NOT NULL DEFAULT NOW()`).
      - Partial unique indexes & reversal invariants:
        - **Initial movements only (`RESERVE`, `RESTORE`):** `CREATE UNIQUE INDEX uq_stock_movements_initial ON stock_movements (order_id, listing_id, movement_type) WHERE movement_type IN ('RESERVE', 'RESTORE');` (enforces at most one initial `RESERVE` and one whole-order `RESTORE` per `(order_id, listing_id)`, matching `UNIQUE (order_id, listing_id)` on `order_item_snapshots`, without blocking multiple subsequent adjustments).
        - **Adjustment idempotency (`RESERVE_ADJUST`, `RESTORE_ADJUST`):** `CREATE UNIQUE INDEX uq_stock_movements_adjust_reserve_op ON stock_movements (order_id, listing_id, operation_id) WHERE movement_type = 'RESERVE_ADJUST';` and `CREATE UNIQUE INDEX uq_stock_movements_adjust_restore_op ON stock_movements (order_id, listing_id, operation_id, reversed_movement_id) WHERE movement_type = 'RESTORE_ADJUST';` (permits multiple distinct adjustment operations on the same `(order_id, listing_id)` while blocking duplicate execution of the same operation).
        - **Exact 1-to-1 reversal uniqueness:** `CREATE UNIQUE INDEX uq_stock_movements_reversed_id ON stock_movements (reversed_movement_id) WHERE reversed_movement_id IS NOT NULL;` paired with `CHECK ((movement_type IN ('RESERVE', 'RESERVE_ADJUST') AND reversed_movement_id IS NULL) OR (movement_type IN ('RESTORE', 'RESTORE_ADJUST') AND reversed_movement_id IS NOT NULL))` so every `RESTORE` or `RESTORE_ADJUST` references the exact movement it reverses and no movement can be reversed twice.
    - **Reservation (`PLACED -> ACCEPTED` or `OP-05` late approval from `PLACED`):** Locks `orders` row (`FOR UPDATE`), checks `stock_reserved_at IS NULL`, locks `seller_listings` (`ORDER BY id ASC FOR UPDATE`), verifies `seller_is_available = TRUE` and `stock_qty >= ordered_qty` for `NUMERICAL` items, decrements `stock_qty`, sets `stock_reserved_at = NOW()`, and inserts `RESERVE` rows recording `quantity_delta = -ordered_qty`. (If an item in the order is `TOGGLE`, no `RESERVE` row is written—only `seller_is_available = TRUE` is checked.) On late approval shortfall (`OP-05`), cancels cleanly with **`SEL_OUT_OF_STOCK`** and notifies both parties via the outbox.
    - **Restoration from Original Reservation Record (Pre-Handover Cancellation):** Locks `orders` row (`FOR UPDATE`), verifies `stock_reserved_at IS NOT NULL AND stock_restored_at IS NULL` and `order_status` is a cancellable post-accept state, and selects **only currently unreversed** reservation movements using `NOT EXISTS` (avoiding `NOT IN` `NULL`-trap bugs):
      ```sql
      SELECT m.id, m.listing_id, m.movement_type, m.operation_id, m.quantity_delta
      FROM stock_movements m
      WHERE m.order_id = :order_id
        AND m.movement_type IN ('RESERVE', 'RESERVE_ADJUST')
        AND NOT EXISTS (
            SELECT 1 FROM stock_movements r
            WHERE r.reversed_movement_id = m.id
        )
      ORDER BY m.listing_id ASC, m.created_at ASC;
      ```
      If unreversed rows exist, lock `seller_listings` (`WHERE id = ANY(:reserved_listing_ids) ORDER BY id ASC FOR UPDATE` — **omitting `deleted_at IS NULL` so soft-deleted items still restore accurately**). Because `stock_mode` cannot change while unresolved numerical reservations exist, every affected listing is guaranteed to remain `NUMERICAL` with non-null `stock_qty`. Restoration sums **`ABS(m.quantity_delta)`** from those unreversed `stock_movements` rows—**never inferring historical quantities from current listing settings and never reversing an already-reversed movement**—increments `stock_qty = stock_qty + restored_qty`, **never** overwrites `seller_is_available`, inserts a `RESTORE` row (`operation_id = NULL`) referencing an unreversed `RESERVE` (`reversed_movement_id = m.id`), and inserts `RESTORE_ADJUST` rows (`operation_id = m.operation_id`) referencing each unreversed `RESERVE_ADJUST` (`reversed_movement_id = m.id`). In all cancellable post-accept cases (including if prior modifications already restored all numerical items), set `orders.stock_restored_at = NOW()`. Concurrent duplicate cancellation requests block on `orders FOR UPDATE`, see `stock_restored_at IS NOT NULL`, and return idempotently without double-restoring.
  - **Inventory-Changing Order Modifications (`OP-05` Pre-Reserve vs. `FYP Stretch` Post-Reserve):**
    - *Pre-Reservation (`PLACED` / `OP-05` item removal before `ACCEPTED`):* Because `orders.stock_reserved_at IS NULL`, removing/adjusting items in `PLACED` safely updates `order_item_snapshots` before any `RESERVE` movement exists; full reservation then runs at `ACCEPTED`.
    - *Post-Reservation (`MODIFICATION_REQUESTED` from `ACCEPTED` — kept in **FYP Stretch**):* Quantity or item changes **after** stock reservation (`stock_reserved_at IS NOT NULL`) **must NOT simply overwrite `order_item_snapshots.quantity` in place**. Approval requires an explicit atomic inventory-adjustment transaction (`orders FOR UPDATE` + `seller_listings ORDER BY id ASC FOR UPDATE`) keyed by a distinct `operation_id` (the modification request ID):
      - *Quantity increase / added listing:* Inserts a `RESERVE_ADJUST` row (`quantity_delta = -added_qty`, `operation_id = mod_id`) and decrements `stock_qty`.
      - *Quantity reduction / removed listing:* Queries unreversed `RESERVE`/`RESERVE_ADJUST` rows for that `(order_id, listing_id)` via `NOT EXISTS`, reverses **each** of those unreversed rows strictly 1-to-1 (an unreversed `RESERVE` is reversed using `RESTORE` with `operation_id = NULL`, and an unreversed `RESERVE_ADJUST` is reversed using `RESTORE_ADJUST` carrying `operation_id = m.operation_id`, both with `reversed_movement_id = m.id`), restores the net removed/reduced quantity to `stock_qty`, and—if a smaller positive quantity remains reserved on the order—inserts a fresh **`RESERVE_ADJUST`** row (`quantity_delta = -new_qty`, `operation_id = mod_id`) for that remaining quantity in the same atomic transaction alongside updating the single `UNIQUE (order_id, listing_id)` snapshot row. Subsequent cancellation then finds only that replacement row (or zero rows if removed), guaranteeing exact restoration with zero `uq_stock_movements_reversed_id` collisions.
      - Complex post-reservation modifications remain in **FYP Stretch** unless this complete adjustment workflow is explicitly validated.
  - **Soft-Delete & Snapshots:** `order_item_snapshots` freezes item name, unit, price, quantity, and `listing_id` (`ON DELETE RESTRICT`) at placement so soft-deleting (`deleted_at = NOW()`) hides storefront visibility while keeping historical receipts and restoration intact.
- **Database Integrity Requirements for `docs/05_DATABASE_ERD.md`:**
  - `CHECK (stock_qty IS NULL OR stock_qty >= 0)` and `CHECK ((stock_mode = 'NUMERICAL' AND stock_qty IS NOT NULL) OR (stock_mode = 'TOGGLE' AND stock_qty IS NULL))`.
  - `order_item_snapshots` with `UNIQUE (order_id, listing_id)` and frozen `unit`/`price`/`quantity`.
  - `orders.stock_reserved_at` / `orders.stock_restored_at` timestamps + `stock_movements` (`order_item_snapshot_id`, `operation_id`, `quantity_delta`, `reversed_movement_id`, `CHECK` requiring `operation_id NOT NULL` on adjustments and `reversed_movement_id NOT NULL` on `RESTORE`/`RESTORE_ADJUST`, partial unique index `uq_stock_movements_initial` on `('RESERVE', 'RESTORE')`, partial unique adjustment indexes on `operation_id`, and `UNIQUE (reversed_movement_id) WHERE reversed_movement_id IS NOT NULL`).
  - `seller_listings.seller_is_available` and `seller_listings.deleted_at`.

### 4.4 Atomic Max-3 Concurrent `PLACED` Orders & Lock-First Idempotency (`PTS-08`)
To eliminate both concurrent `Idempotency-Key` race conditions and concurrent bursts bypassing the **maximum 3 open `PLACED` orders per customer** limit, `POST /orders` executes under explicit **`READ COMMITTED`** PostgreSQL transaction isolation:
1. **Begin the transaction under `READ COMMITTED` isolation** (`SET TRANSACTION ISOLATION LEVEL READ COMMITTED` / SQLAlchemy `isolation_level="READ COMMITTED"`, which is PostgreSQL's default and **must NOT be raised to `REPEATABLE READ`** for this lock-first pattern).
2. **Acquire the customer's `user_profiles` row lock (`FOR UPDATE`) FIRST:**
   ```sql
   SELECT id, is_restricted, restriction_until
   FROM user_profiles
   WHERE id = :customer_id
   FOR UPDATE;
   ```
   This serializes all concurrent `POST /orders` requests **for that customer** (with zero blocking across different customers) before any idempotency or count check executes.
3. **Check `(customer_id, idempotency_key)` AFTER acquiring the lock:**
   ```sql
   SELECT *
   FROM orders
   WHERE customer_id = :customer_id
     AND idempotency_key = :idempotency_key;
   ```
4. **If the order exists, return the existing order** immediately without creating anything or modifying stock/timers.
5. **Otherwise check the maximum 3 `PLACED` orders cap:**
   ```sql
   SELECT COUNT(*)
   FROM orders
   WHERE customer_id = :customer_id
     AND order_status = 'PLACED';
   ```
   If `count >= 3` (or customer is restricted), roll back and reject (`MAX_OPEN_ORDERS_REACHED` / `403`).
6. **Insert the `PLACED` order, `order_item_snapshots`, `OP-01` timer job, and notification outbox records atomically** within the same transaction.
- **Why `READ COMMITTED` + `UNIQUE (customer_id, idempotency_key)` Is Required:** Retain **`UNIQUE (customer_id, idempotency_key)`** on `orders` as the final schema invariant. When two identical requests (A and B) arrive concurrently, both block at Step 2 on `user_profiles ... FOR UPDATE`. Request A commits first and releases the lock. Under **`READ COMMITTED`**, each subsequent SQL statement inside Request B's transaction acquires a **fresh snapshot reflecting all commits prior to that statement**—so Request B's Step 3 (`orders` lookup) and Step 5 (`COUNT(*)`) are guaranteed to observe Request A's newly committed order (even though `user_profiles` itself was only locked and not updated) and return Request A's existing order cleanly. *(By contrast, `REPEATABLE READ` freezes the transaction snapshot at Step 2 before Request A commits and would fail to see Request A's inserted `orders` row.)*

### 4.5 Transactional Notification Outbox, At-Least-Once Dispatch & Polling Resilience (`PTS-03`)
- **Transactional Outbox Pattern (Durable Tasks, At-Least-Once FCM):**
  - Inside the **exact same database transaction** as any order state transition:
    1. Insert the durable bilingual record into **`notifications`** (`id`, `user_id`, `target_role`, `order_id`, `idempotency_key`, `title_en`, `title_ur`, `body_en`, `body_ur`, `deep_link_route`, `is_read`, `created_at`)—this is the authoritative in-app notification history shown in the Notification Feed and active polling.
    2. Insert a delivery task into **`notification_outbox`** (`id`, `notification_id`, `idempotency_key`, `target_user_id`, `target_role`, `payload_json`, `status` [`PENDING` | `SENT` | `FAILED`], `attempts`, `max_attempts`, `next_retry_at` [initialized to `NOW()`], `last_error`, `created_at`, `sent_at`).
  - **Delivery Guarantee (`At-Least-Once` Push, NOT Guaranteed `Exactly-Once` FCM):** PostgreSQL provides durable notification task persistence, and the existing FastAPI in-process background worker (polling `notification_outbox` every **2–5 seconds** with zero Redis/Celery needed) provides **at-least-once FCM delivery attempts** via this exact dispatch query:
    ```sql
    SELECT id, notification_id, idempotency_key, target_user_id, target_role, payload_json, attempts
    FROM notification_outbox
    WHERE status = 'PENDING'
      AND next_retry_at <= NOW()
    ORDER BY next_retry_at ASC
    LIMIT 50
    FOR UPDATE SKIP LOCKED;
    ```
    Only due `PENDING` rows (`next_retry_at <= NOW()`) are selected; `SENT`, `FAILED`, and future-scheduled retry rows (`next_retry_at > NOW()`) are never dispatched prematurely.
  - **Safe Single-Worker Dispatch Boundaries & Bounded External Timeouts:**
    1. *Short Fetch/Claim Transaction (`Tx A`):* Execute the due-row query above inside a short transaction and **commit/close `Tx A` before making any external FCM HTTP request**—never holding database transactions or `FOR UPDATE` row locks open while waiting on external network I/O.
    2. *Bounded External FCM Call (No Open DB Transaction):* Dispatch each fetched push to FCM with strict bounded HTTP timeouts (e.g., `connect <= 2s`, `read <= 5s`) so slow or stalled network calls cannot hang the worker loop.
    3. *Short Outcome Transaction (`Tx B`):* On FCM acceptance, open a short transaction to set `status = 'SENT'`, `sent_at = NOW()`. On handled FCM failures (timeout, provider 5xx, or invalid token → deactivate token in `user_device_tokens`), open a short transaction to increment `attempts = attempts + 1`, record `last_error`, compute backoff (`+10s`, `+30s`, `+60s`), and mark `status = 'FAILED'` once `attempts >= max_attempts` (`5`)—never rolling back orders or deleting durable `notifications` history.
    4. *FYP Explicit Single-Dispatcher Operational Guarantee & Runtime Enforcement:*
       - **One Active Dispatcher:** Exactly **one** active `notification_outbox` dispatcher process is permitted in FYP/early launch.
       - **Sequential, Non-Overlapping Polling Loop:** Its polling loop runs as one sequential loop (`while not shutdown`), finishing the entire fetched batch (bounded FCM requests and `Tx B` outcome commits) before beginning the next `Tx A` batch-fetch cycle.
       - **Runtime Startup Fail-Fast & Single-Host Lock Enforcement:** Because `Tx A` commits before FCM HTTP I/O (so a concurrent second dispatcher would select the same `PENDING` rows), single-dispatcher mode is **enforced operationally in runtime startup**, not left as documentation-only advice:
         1. Worker loops inside FastAPI are **disabled by default** (`ENABLE_IN_PROCESS_WORKER=false`); only the explicit standalone worker entrypoint (`python -m app.worker`) runs dispatchers in production/VPS setups, OR in single-process laptop demo mode (`ENABLE_IN_PROCESS_WORKER=true`), FastAPI startup asserts single-worker ASGI config (`WEB_CONCURRENCY == 1`) and aborts startup if `workers > 1` is detected.
         2. On the host machine (Local Dev, FYP Demo, or single-instance VPS), the dispatcher acquires an exclusive non-blocking OS file lock (`fcntl.flock` on `/tmp/sabziwala_worker.lock`) on startup and exits immediately with an error if any second local process is already running.
         3. *Supavisor `:6543` & Multi-Host Limitation:* Session-level PostgreSQL advisory locks (`pg_advisory_lock`) are **not** used because Supavisor transaction pooling (`:6543`) multiplexes backend sessions. Local OS `flock` enforces single-dispatcher exclusivity on one host; **multi-host / rolling-container cloud deployments are strictly prohibited until Phase 2 durable leases are active**.
       - **Post-`Tx A` Crash Recovery:** Because `Tx A` commits before FCM I/O without marking rows `SENT`, if the dispatcher crashes after `Tx A` commits and before `Tx B` finishes, unprocessed rows remain `PENDING` (`next_retry_at <= NOW()`) and are automatically recovered when the dispatcher restarts.
    5. *Future Multi-Dispatcher Scaling (Phase 2):* If multiple concurrent outbox dispatchers or rolling multi-host deployments are introduced in Phase 2, the durable **claim/lease** (`status = 'PROCESSING'` or `locked_until = NOW() + INTERVAL '30s'`, `claimed_by` stamped in `Tx A` and committed before calling FCM) plus stale-claim recovery (`locked_until < NOW()`) **must** be implemented before enabling concurrent dispatchers—never holding database locks or transactions open across FCM calls.
  - **Crash-Window Duplicate Push & Client-Side Deduplication:** If FCM accepts a push request and the worker crashes (or loses DB connectivity) **before** `Tx B` marks the `notification_outbox` row `SENT`, the row remains `PENDING` (`next_retry_at <= NOW()`), so the restarted worker recovers and sends the push again (with `attempts` unchanged if the crash occurred before failure recording). Therefore, every FCM data payload includes the durable **`notification_id`** (and `idempotency_key`), and **the Flutter app (and Admin dashboard) must perform client-side deduplication** using `notification_id` / `idempotency_key` (e.g., tracking recently processed IDs locally) so a retried push never displays duplicate local banners or triggers duplicate UI actions.
  - **Recipient-Distinguishing Idempotency Keys:** A single order event (such as `PLACED`, `OP-01` expiry, cancellation, or admin verdict) frequently notifies **both** the customer and the seller (or multiple admins). Notification `idempotency_key` values **must incorporate both event identity and recipient identity** (e.g., `order:{order_id}:{event_type}:{event_seq}:user:{recipient_user_id}:{target_role}`) so one recipient's notification insert never suppresses or collides with another recipient's notification.
  - **Best-Effort Push Isolation:** If external FCM delivery fails persistently (`attempts >= max_attempts`), the row moves to `FAILED` in `Tx B` while the order state and durable `notifications` feed remain completely unaffected.
- **Database Requirements for `docs/05_DATABASE_ERD.md`:** `notifications` (`UNIQUE (idempotency_key)`) and `notification_outbox` (`FK notification_id`, `UNIQUE (idempotency_key)`, partial index `(next_retry_at) WHERE status = 'PENDING'`).
- **Polling Recovery:** Active Flutter tracking/order-queue screens poll FastAPI every **10–15 seconds** (configurable) while foregrounded, pausing/backing off when idle, and immediately re-syncing on app resume, network reconnect, or FCM wakeup.

### 4.6 Background Timer Worker & 60s Sweep (`PTS-02` — 13 Register Entries)
All 8 state-changing timers and 5 periodic monitors preserve approved business rules and durations:
- **Single Logical Scheduler:** Runs as `--workers 1` in FYP/early launch (or a single `python -m app.worker` process if API workers scale).
- **Unambiguous Scheduling Columns (`run_at` + `next_retry_at`):**
  - `run_at` (`TIMESTAMPTZ NOT NULL`): immutable original scheduled deadline (e.g., `NOW() + 15m` for `OP-01`), preserved for timer SLA auditing.
  - `next_retry_at` (`TIMESTAMPTZ NOT NULL`): the **single execution/retry due-time column** polled by the worker. On initial job creation, **`next_retry_at` is initialized equal to `run_at`** (so initial attempt fires when `run_at <= NOW()`). On a handled execution failure (`Tx 2`), `next_retry_at` advances to `NOW() + backoff` while `run_at` remains unchanged.
  - **Database Index Support (`docs/05_DATABASE_ERD.md`):** Partial due-job index `CREATE INDEX ix_scheduled_jobs_due ON scheduled_jobs (next_retry_at) WHERE status = 'PENDING';` alongside `uq_scheduled_jobs_active_order_type`.
- **Concurrency, Idempotency, Failure Recording & Crash Recovery (`ADR-TIMER-LOCK-01` Erratum):**
  - Partial unique index `CREATE UNIQUE INDEX uq_scheduled_jobs_active_order_type ON scheduled_jobs (order_id, job_type) WHERE status = 'PENDING';` blocks duplicate active timers.
  - **Deprecated Pattern Removed & Explicitly Prohibited:** The superseded `scheduled_jobs ... FOR UPDATE SKIP LOCKED` candidate-discovery instruction has been **removed**. Because manual order transitions (`accept`, `cancel`, `unavailable-items`, `handover`, `prep-cancel/resolve`) lock `orders FOR UPDATE` before modifying/cancelling `scheduled_jobs`, holding `FOR UPDATE` / `FOR UPDATE SKIP LOCKED` on `scheduled_jobs` while acquiring `orders FOR UPDATE` is strictly prohibited across all worker code paths; the timer worker MUST enforce the exact same canonical lock order (`orders FOR UPDATE` → `scheduled_jobs FOR UPDATE`).
  - **Complete Timer Execution & Failure Sequence (Unlocked `Tx 0` → `Tx 1` → Rollback + `Tx 2`, Matching API v1.4 Sec 11.1):**
    1. *Unlocked Candidate Discovery (`Tx 0`, Read-Only):* Discover due `PENDING` candidates without acquiring row locks (single logical scheduler ensures no competing timer workers):
       ```sql
       SELECT id, order_id, job_type
       FROM public.scheduled_jobs
       WHERE status = 'PENDING'
         AND next_retry_at <= NOW()
       ORDER BY next_retry_at ASC, id ASC
       LIMIT 50;
       ```
       Future-scheduled (`next_retry_at > NOW()`), `'CANCELLED'`, `'EXECUTED'`, and `'FAILED'` jobs are excluded.
    2. *Business Operation Transaction (`Tx 1`, Explicit `READ COMMITTED`):* For each candidate `(job_id, order_id)`:
       - **Lock `orders` FIRST:** `SELECT ... FROM public.orders WHERE id = :order_id FOR UPDATE;`
       - **Lock `scheduled_jobs` SECOND:** `SELECT ... FROM public.scheduled_jobs WHERE id = :job_id FOR UPDATE;`
       - **Post-Lock Revalidation:** Verify `scheduled_jobs.status = 'PENDING' AND next_retry_at <= NOW()` (no-op if already resolved/rescheduled concurrently) and revalidate `orders.order_status` (marking `scheduled_jobs.status = 'CANCELLED', cancelled_at = NOW()` if the order moved manually).
       - **Atomic Execution:** Apply the atomic state transition (acquiring `seller_listings ORDER BY id ASC FOR UPDATE` and 1-to-1 `stock_movements` reversals where applicable) + `order_status_history` + `notifications` + `notification_outbox` + `scheduled_jobs.status = 'EXECUTED', executed_at = NOW()`, and commit `Tx 1`.
    3. *Rollback on Failure:* If any exception occurs during `Tx 1`, explicitly **roll back `Tx 1`** so all partial order, listing, and ledger mutations are completely discarded and row locks are released.
    4. *Failure Recording (`Tx 2`) & Separate `23505` Classification Transaction (Explicit `READ COMMITTED`, Identical to API v1.4 Sec 11.1):*
       - **Ordinary Failures (Non-`23505`):** Immediately open short **`Tx 2`** (`READ COMMITTED`), lock **`SELECT ... FROM public.scheduled_jobs WHERE id = :job_id FOR UPDATE`** *(single-table lock only; never inverts with `orders`)*, re-verify `status = 'PENDING'` (preserving any concurrent manual `'CANCELLED'`), increment `attempts = attempts + 1`, record truncated `last_error`, keep `run_at` immutable, and apply:
         - **Five Total Attempts (1 Initial Attempt + 4 Retries, `max_attempts = 5`):** On retryable/transient failures (`40001` `serialization_failure`, `40P01` `deadlock_detected`, `55P03` `lock_not_available`, `57014` statement timeout, `08*`/`53300`/`57P0*` transient connection/pooler errors), schedule retries after failures 1–4 as **`10s` (after attempt 1) → `30s` (after attempt 2) → `60s` (after attempt 3) → `120s` (after attempt 4)** via `next_retry_at = NOW() + backoff`. When **attempt 5 fails** (`attempts >= max_attempts`), mark **`status = 'FAILED'`** and emit critical alert `CRITICAL_TIMER_JOB_FAILED`.
         - **Permanent SQLSTATE/Domain Failures:** Deterministic unrecoverable errors (`23514` `check_violation`, `23502` `not_null_violation`, `23503` `foreign_key_violation`, `P0001` deterministic trigger violation, unknown `job_type`, corrupt `payload_json`) mark **`status = 'FAILED'`** immediately without retrying and emit `CRITICAL_TIMER_JOB_FAILED`.
       - **Separate Post-Rollback `23505` (`unique_violation`) Classification Transaction (Canonical `orders → scheduled_jobs` Lock Order):** Do **not** blindly mark every `IntegrityError` permanent and do **not** acquire `orders FOR UPDATE` inside single-table `Tx 2`. When `Tx 1` raises `23505`, roll back `Tx 1`, open a **separate classification transaction (`READ COMMITTED`)**, lock **`orders FOR UPDATE`** first and **`scheduled_jobs FOR UPDATE`** second, recheck **`job.status == 'PENDING'`** (no-op if concurrently cancelled/executed), and inspect the violating constraint vs. target domain state:
         - If the intended domain outcome is already satisfied, resolve the job cleanly (`EXECUTED` or `CANCELLED`) and commit.
         - Otherwise classify: if permanent, record `status = 'FAILED'` (`attempts = attempts + 1`, immutable `run_at`, emit `CRITICAL_TIMER_JOB_FAILED`) inside this classification transaction; if retryable, roll back the classification transaction and delegate to the single-table **`Tx 2`** failure-recording path above.
    5. *Abrupt Crash Recovery:* Because `Tx 0` holds no lock or persistent lease and `Tx 1` is atomic, an abrupt worker crash (`SIGKILL`/OOM/power loss) before `Tx 2` commits causes PostgreSQL to roll back `Tx 1` and leaves the job `PENDING` with `next_retry_at <= NOW()`, so the restarted worker automatically rediscovers and recovers it.
  - The 5 periodic flag monitors run every `60 seconds` inside **one transaction** guarded by `SELECT pg_try_advisory_xact_lock(hashtext('sabziwala_60s_sweep'));` (transaction-scoped, safe with Supavisor pooler) with idempotent alert timestamps so reminders are not repeated every minute.
- **Timezones:** Store all `TIMESTAMPTZ` values in **UTC**; compute/display shop hours and Today/Tomorrow slots in **`Asia/Karachi` (`UTC+5`, no DST)**.

### 4.7 Hosting & Environment Separation
| Environment | Setup | Availability & Timer Reality |
|---|---|---|
| **1. Local Dev** | Laptop running FastAPI (`uvicorn --reload` + worker), React Admin (`vite`), Flutter emulator/device + Supabase Free Tier (or local Postgres). | Timers execute only while both the worker and database are available; laptop sleep, shutdown, connectivity loss, or database unavailability interrupts execution, and overdue `PENDING` jobs are recovered upon worker restart. Supabase Free Tier pauses after ~7 days inactivity. |
| **2. University FYP Demo** | **Recommended ($0):** Run FastAPI + worker on an awake demo laptop/local machine over local Wi-Fi/tunnel + an active Supabase project.<br/>**Cloud Caveat:** Free sleeping PaaS tiers sleep after ~15 min idle, interrupting background timers. Do not use sleeping free tiers for unattended timer demos. | Awake laptop demo provides reliable `$0` live demonstration while worker & DB remain online (with restart recovery for pending jobs); use a low-cost always-on VPS (~$5/mo) only if unattended multi-day public URL grading is required. |
| **3. Production (Commercial)** | Always-on paid backend instance (`uvicorn` + single worker process) + **Supabase Pro** (no 7-day pause, automated backups). | Continuous always-on SLA hosting with resilient timer and outbox recovery. |

### 4.8 Location Choice: Haversine (FYP) vs. PostGIS (Phase 2) (`PTS-04`)
- **Explicit FYP Choice — SQL Haversine (Zero PostGIS Setup Dependency):**
  - `faisalabad_areas` stores curated real neighborhood names (`name_en`, `name_ur`, `city_id`) and **`centroid_lat` / `centroid_lng` (`DOUBLE PRECISION`)**. Seller shops and customer addresses store **`lat` / `lng` (`DOUBLE PRECISION`)**, with standard **B-tree indexes** on relational filter columns (`city_id`, `area_id`, `(is_verified_active, city_id)`, `(lat, lng)`).
  - **Indexing Clarification:** Ordinary B-tree indexes on `lat` and `lng` **do not automatically accelerate arbitrary two-dimensional Haversine distance formulas** (`acos(...)`). For the FYP's expected small city-level Faisalabad catalogue, simple SQL Haversine distance calculation after relational filtering (`is_verified_active = TRUE`, `city_id`) executes in a few milliseconds without PostGIS.
  - **Optional Bounding-Box Prefilter:** If seller counts grow prior to Phase 2, queries may apply a coarse coordinate bounding-box prefilter (`lat BETWEEN :min_lat AND :max_lat AND lng BETWEEN :min_lng AND :max_lng`)—which can leverage B-tree range filtering on `lat`—before evaluating exact SQL Haversine distance (`d_km`) and sorting.
  - **GPS-to-Area Rule:** GPS snaps to nearest `faisalabad_areas` centroid within configurable `gps_snap_threshold_km` (default **`3 km`** in `platform_settings`); otherwise prompts manual selection. Delivery checks `area_id IN seller_service_areas` + optional Haversine radius `<= max_delivery_radius_km`; Pickup uses `10 km` default (`city_wide=true` option).
- **Commercial Phase 2 Upgrade:** Migrate coordinates to **`PostGIS` (`GEOGRAPHY(Point/MultiPolygon, 4326)` + `GIST` spatial indexes)** when verified Faisalabad neighborhood boundary polygons (`ST_Covers`) are acquired.

### 4.9 Media, Localization, Phone Privacy & Performance Targets (`PTS-06`–`PTS-10`)
- **Media Storage (`PTS-06`):** `product-images` (public read), `verification-docs` & `dispute-evidence` (private, 5-min FastAPI signed URLs after ownership check). Flutter compresses uploads (`max 1280px`, ~`80%` quality; max `2 MB` / `5 MB`).
- **Bilingual & Search (`PTS-07`):** Unified Flutter app uses `app_en.arb`/`app_ur.arb` (`ur_PK` RTL) + `pg_trgm` / `ILIKE` search on English, Urdu, and Roman Urdu aliases; paginated (max 20 shops / 30 items per page).
- **Phone Privacy (`PTS-05`):** Counterparty `contact_phone` is returned only **until the 2-hour issue window closes AND `complaint_open = false`** (preserved through early `COMPLETED` until 2h finishes); masked (`null`) once closed.
- **Rate Limits & Catalogue Versioning (`PTS-08`–`PTS-10`):** Single-instance `slowapi` sliding-window rate limits on auth, `POST /orders`, and guest discovery; `global_product_versions` audit snapshots; authenticated read-only `GET /api/v1/sellers/{seller_id}/voice-catalogue` seam.
- **Benchmark Targets (Unvalidated Provisional Targets, NOT Guarantees):**
  - *Conditions:* Single FastAPI instance + indexed PostgreSQL (`< 1,000` active listings, `< 20` concurrent requests, paginated 20 shops / 30 items, excluding cellular 3G/4G network latency).
  - *Server + DB Benchmark Targets:* Discovery/Catalogue **< 150 ms p95**; atomic Order State Transitions **< 200 ms p95**.
  - *Client-Perceived 4G Target:* **< 1.0–1.5 s p95** (dependent on local carrier signal).

---

## 5. Seller Ranking Parameters (Provisional & Configurable)

- **FYP Mandatory Ranking (Simpler Deterministic Option):** Tier 1 (`is_currently_open = true`) ordered deterministically by **`distance_km ASC, seller_id ASC`**, followed by Tier 2 (`is_currently_open = false`) grayed out ordered by `distance_km ASC`.
- **FYP Stretch / Commercial Composite Ranking (`PROPOSED` Unvalidated Defaults — Configurable by `super_admin` in `platform_settings`):**

```text
RankScore = (w_d * DistanceScore) + (w_r * RatingScore) + (w_rel * ReliabilityScore)
Provisional defaults: w_d = 0.40, w_r = 0.35, w_rel = 0.25

1. DistanceScore = max(0.0, 1.0 - (d_km / D_max))
   D_max = Delivery: seller.max_delivery_radius_km if set, else 25 km city cap.
           Pickup:   10 km default (25 km if city_wide=true).

2. RatingScore (Bayesian Smoothed):
   If v == 0: smoothed_stars = R_prior
   Else:      smoothed_stars = ((v * R_seller) + (m * R_prior)) / (v + m)
   RatingScore = (smoothed_stars - 1.0) / 4.0   (R_prior = 4.0, m = 5)

3. ReliabilityScore (Rolling 30 Days):
   Let n = orders reaching seller accept/reject OR 15-min OP-01 expiry in 30 days.
   penalty = (0.35 * r_expire) + (0.35 * r_seller_cancel)
           + (0.15 * r_missed_slot) + (0.15 * r_unack_intercept)
   raw_score = clamp(1.0 - penalty, 0.0, 1.0)
   ReliabilityScore = ((n * raw_score) + (5 * 0.85)) / (n + 5)
   (Same denominator n for all 4 rates; if n == 0, 0.85. Upheld complaints logged
    at MVP and factored into ReliabilityScore in Commercial Phase 2.)
```

---

## 6. Traceability Reference

- **PTS-01** → Unified Flutter app auth, in-app UI mode switch, independent API authorization, SMTP caveat, `super_admin` CLI bootstrap (`D-04`, `D-25`, `FR-CUS-007/018`, `FR-SEL-001`, `FR-ADM-001`, `NFR-001/007`)
- **PTS-02** → `scheduled_jobs` partial unique index, unlocked `Tx 0` timer discovery + `orders FOR UPDATE → scheduled_jobs FOR UPDATE` lock order (`ADR-TIMER-LOCK-01`), `pg_try_advisory_xact_lock`, UTC + `Asia/Karachi` (`OP-01`–`OP-07`, `D-20`, `NFR-005`)
- **PTS-03** → Transactional `notifications` + `notification_outbox`, worker FCM delivery, 10–15s polling recovery (`D-24`, `D-28`)
- **PTS-04** → Haversine `faisalabad_areas` (`3 km` snap, `10 km` pickup) for FYP; PostGIS polygons deferred (`D-02`, `D-12`, `PBD-02`)
- **PTS-05** → `sabziwala_api_role` (`LOGIN`, `NOBYPASSRLS`), table-scoped policies/grants, `anon`/`authenticated` revoked, FastAPI authoritative RBAC/ownership checks, 2h phone privacy (`D-04`, `OP-06`, `OP-08`)
- **PTS-06** → `Supabase Storage` buckets + 5-min signed URLs (`D-10`, `D-18`, `D-26`, `OP-09`, `NFR-002`)
- **PTS-07** → Single Flutter app EN/UR `RTL` + `pg_trgm`/`ILIKE` search (`D-28`, `NFR-006`)
- **PTS-08** → `ORDER BY id ASC FOR UPDATE` stock lock, `seller_is_available` separation, historical `stock_movements` deltas (`reversed_movement_id`), lock-first idempotent max-3 `PLACED` orders (`D-08`, `D-09`, `OP-05`, `NFR-004/008`)
- **PTS-09** → Future Urdu Voice authenticated catalogue seam (`D-01`, `NFR-010`)
- **PTS-10** → `global_product_versions` snapshot sync (`D-23`, `PBD-18`)

---

## 7. Approval Status & Next Step

- **Approval Status:** `APPROVED (v2.8 Baseline) + Erratum v2.9 (Section 4.6 Technically Accepted)` (`ADR-TIMER-LOCK-01` Option A).
- **Next Step:** Provision PostgreSQL / Supabase environment, execute approved `05` v1.6 migrations and the 6 `sabziwala_api_role` integration tests, and begin API & worker implementation against `04` v2.9 / `05` v1.6 / `06` v1.4.
- **File Location:** `docs/04_TECHNICAL_ARCHITECTURE.md`
