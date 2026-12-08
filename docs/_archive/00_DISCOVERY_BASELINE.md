# 00_DISCOVERY_BASELINE.md — Sabzi Wala Product Discovery Baseline

## 1. Purpose

Establish an authoritative, fact-checked discovery baseline for **Sabzi Wala** derived from the approved **Overall Product Ecosystem** diagram and explicit **Product Owner** decisions. This document maintains strict decision boundaries using three status labels:
- **`APPROVED`**: Explicitly established by the approved Overall Product Ecosystem diagram or explicitly confirmed by the Product Owner.
- **`PROPOSED`**: Analytical recommendations or unconfirmed assumptions awaiting explicit user approval.
- **`OPEN/TBD`**: Undefined areas requiring a business or technical decision.

---

## 2. Final Content

### A. What the Approved Ecosystem & Product Owner Decisions Establish (`APPROVED`)

1. **Product Identity & Launch Context:**
   - **Product Name:** Sabzi Wala.
   - **Launch Geography:** Faisalabad (*"Faisalabad Launch & Future Scope"*).
   - **Domain:** Local neighborhood marketplace connecting customers with local sellers for vegetables as well as fruits, eggs, spices, and other relevant everyday items, governed by platform administrators.

2. **Confirmed Technology & Platform Stack:**
   - **Mobile Client:** Single **Flutter Mobile App** with role-based access comprising **Customer Mode**, **Seller Mode**, and a planned **Voice Shopping Interface (Planned)**.
   - **Admin Client:** **React Web Dashboard**.
   - **Core Backend:** **Python FastAPI Backend**.
   - **Data & Infrastructure Services (Supabase):** **Supabase Auth**, **Supabase PostgreSQL**, and **Supabase Storage**.

3. **Confirmed Core Marketplace Rules (Launch):**
   - **Single-Seller Order Constraint:** 1 seller per order (`APPROVED` rule; how the UI handles switching sellers or replacing a cart remains `OPEN/TBD`).
   - **Guest Browsing + Checkout Auth Gate:** Customers browse nearby sellers, compare prices, and view fulfilment options/fees without logging in; authentication is required at checkout.
   - **Payment Method:** Cash on Delivery (COD) at launch.
   - **Fulfilment Modes:** Both **pickup** and **delivery** options are supported, configured per seller alongside service areas and fees.
   - **No Platform-Owned Riders at Launch:** Explicitly stated as *"No platform-owned riders at launch"*; `Future Platform Rider` and `Future Rider Interface` are explicitly **OUTSIDE LAUNCH SCOPE**.
   - **Verified-Order Review Gating:** Reviews are gated by verified orders (Customer box notes *"Verified review after delivery"*; FastAPI notes *"Verified-order review gating"*). The specific completion rule defining eligibility for both delivery and pickup orders remains `OPEN/TBD`.

4. **Confirmed Hybrid Catalogue Direction (`APPROVED` by Product Owner):**
   - **Hybrid Model:** Sabzi Wala provides a predefined **global product library** (commonly sold vegetables and other relevant everyday products) to streamline seller onboarding without restricting seller autonomy.
   - **Broad Product Scope:** Sellers can sell products beyond vegetables—including **fruits, eggs, spices, and other relevant everyday items**.
   - **Seller Shop Freedom:** Sellers can browse and select from the global product library, add or remove products from their shop, create **custom products** (without requiring those items to exist in the global library first or hitting approval bottlenecks), manage their own product names, photos, prices, availability, and selling units, and organize products into relevant categories.
   - **Mandatory Architectural Separation:** The system must strictly separate: (1) **Global product library**, (2) **Seller-specific product listings**, (3) **Product categories**, and (4) **Historical order item snapshots**. Removing a seller listing must not delete the global product or historical order records.
   - **Standardized Matching for Price Comparison:** The system must support standardized product matching where possible—especially for comparing prices across sellers.

5. **Confirmed Future / Separated Capabilities:**
   - **Voice-Assisted Shopping (Planned, Urdu First):** Separated service executing a high-level 5-step pipeline (audio/ASR → product & quantity entity extraction → live matching against selected seller's catalogue & stock → clarification loop → proposed cart returned to Flutter for customer review/approval), constrained by strict guardrails (**cannot place orders independently**; **cannot invent prices, products, quantities, or stock**).

6. **Historical Context (Not Active `APPROVED` Requirements):**
   - **Prior PWA Direction:** A previously discussed Progressive Web App (PWA) direction is recorded here for historical context only. It is **not** an active platform requirement; the approved ecosystem explicitly establishes the **Flutter Mobile App** (Customer & Seller modes) and **React Web Dashboard** (Administrator).
   - **Prior Order Completion & Cart Replacement Ideas:** Any previously discussed mechanisms for order completion confirmation or multi-seller cart replacement are **not `APPROVED`** and remain `OPEN/TBD` unless explicitly confirmed in upcoming discovery rounds.

---

### B. Identified Actors, Components, and Relationships

> **Boundary Note:** The entries below describe **structural actors, system components, and high-level ecosystem interactions** shown in the approved diagram. They do **not** represent finalized user journeys, screen flows, or approved business workflows.

#### B.1 Actors
| Actor | Status | Ecosystem Responsibilities Stated in Diagram |
|---|---|---|
| **Customer** | `APPROVED` (Launch) | Browse nearby sellers (no login); select pickup/delivery & view fee; auth at checkout (1 seller/order, COD); verified review after delivery; (Planned) speaks items to Voice Shopping Interface. |
| **Local Vegetable Seller** | `APPROVED` (Launch) | Manage products, prices & stock; set service areas & delivery fees; accept/reject & fulfil orders; update order status. |
| **Administrator** | `APPROVED` (Launch) | Approve & manage sellers; moderate marketplace & reviews; resolve disputes; oversee seller rankings. |
| **Future Platform Rider** | `APPROVED` as Out of Launch Scope | No platform-owned riders at launch; future access to delivery assignment & tracking. |

#### B.2 System Components
| Layer | Component | Diagram Scope Status | Stated Capabilities in Diagram |
|---|---|---|---|
| **Client Applications** | Flutter Mobile App — **Customer Mode** | `APPROVED` (Launch) | Guest catalogue & price comparison; fulfilment option & fee selector; cart review, auth & COD checkout; order tracking & verified reviews. |
| **Client Applications** | Flutter Mobile App — **Seller Mode** | `APPROVED` (Launch) | Catalogue, pricing & stock manager; pickup/delivery & fee setup; order acceptance & status updates. |
| **Client Applications** | Flutter Mobile App — **Voice Shopping Interface** | `APPROVED` as Planned | Microphone audio capture; clarification prompt dialogue; displays proposed cart for approval. |
| **Client Applications** | **React Web Dashboard** | `APPROVED` (Launch) | Seller verification & approval; dispute & review moderation; category, area & ranking controls. |
| **Core Backend** | **Python FastAPI Backend** | `APPROVED` (Launch) | Order rules (1 seller/order, guest browse, auth gate, COD); fulfilment flow (exposes options/fees → routes placed order → tracks status); trust & ranking (verified-order review gating & seller ranking calculation); catalogue API (serves live seller products, prices & stock). |
| **Data & Infra (Supabase)** | **Supabase Auth** | `APPROVED` (Launch) | Checkout & role login. |
| **Data & Infra (Supabase)** | **Supabase PostgreSQL** | `APPROVED` (Launch) | Sellers, catalogues, stock & areas; orders, fulfilment fees & reviews (plus rankings via FastAPI read/write edge). |
| **Data & Infra (Supabase)** | **Supabase Storage** | `APPROVED` (Launch) | Product photos & seller docs. |
| **Separated Service** | **Voice-Assisted Shopping Pipeline** | `APPROVED` as Planned (Urdu First) | 1. Audio processing & speech recognition (Urdu first); 2. Product & quantity entity extraction; 3. Live matching vs. selected seller's catalogue & stock; 4. Clarification loop (if ambiguous/out of stock); 5. Returns proposed cart to Flutter; bounded by Strict System Guardrails. |
| **Outside Launch Scope** | **Future Rider Interface** | `APPROVED` as Out of Launch Scope | Delivery assignment & tracking. |

#### B.3 High-Level Ecosystem Interactions (Not Finalized Workflows)
1. **Actor ↔ Client Connections:**
   - `Customer` → `Customer Mode` (solid); `Customer` ⇢ `Voice Shopping Interface` (dashed/planned).
   - `Local Vegetable Seller` → `Seller Mode` (solid).
   - `Administrator` → `React Web Dashboard` (solid).
   - `Future Platform Rider` ⇢ `Future Rider Interface` (dashed/out-of-scope).
2. **Client ↔ Backend Interactions:**
   - `Customer Mode` ↔ `Python FastAPI Backend`: Browse, select fulfilment/fee, checkout COD & submit review.
   - `Seller Mode` ↔ `Python FastAPI Backend`: Configure stock/prices/delivery, accept/reject & update status.
   - `React Web Dashboard` ↔ `Python FastAPI Backend`: Approve sellers, moderate disputes & manage rankings.
   - `Future Rider Interface` ⇢ `Python FastAPI Backend`: Future delivery status (dashed).
3. **Planned Voice Interaction Loop:**
   - `Voice Shopping Interface` ⇢ `Voice-Assisted Shopping Pipeline`: Stream microphone audio.
   - `Voice-Assisted Shopping Pipeline` ↔ `Python FastAPI Backend`: Query live seller catalogue & stock.
   - `Voice-Assisted Shopping Pipeline` ⇢ `Voice Shopping Interface`: Clarification / Proposed cart.
   - `Voice Shopping Interface` ⇢ `Customer Mode`: Customer reviews & approves cart.
4. **Backend ↔ Supabase Interactions:**
   - `Python FastAPI Backend` ↔ `Supabase Auth`: Verify checkout & role tokens.
   - `Python FastAPI Backend` ↔ `Supabase PostgreSQL`: Read/write orders, stock & rankings.
   - `Python FastAPI Backend` ↔ `Supabase Storage`: Manage product images & files.

---

### C. Business Capabilities Visible in the Ecosystem (Updated with Approved Hybrid Catalogue Direction)

> **Distinction:** The capabilities below reflect **functional areas visible in the ecosystem diagram and confirmed Product Owner direction**. Exact step-by-step **user journeys**, **screen flows**, **edge-case rules**, and **business workflows** are **not yet defined (`OPEN/TBD`)**.

#### Launch Capabilities (`APPROVED` High-Level Areas)
1. **Unauthenticated Marketplace Discovery & Price Comparison:** Guests can browse nearby sellers, inspect seller catalogues across vegetables, fruits, eggs, spices, and everyday items, view fulfilment options/fees, and compare prices across sellers using standardized product matching where listings link to the global product library.
2. **Hybrid Seller Catalogue, Pricing & Availability Management:** Sellers manage their individual shop inventories via Seller Mode by selecting items from a predefined global product library or creating custom products directly, organizing products into relevant categories, and managing their own product names, photos, prices, availability/stock, and selling units—without altering global library items or historical orders when removing a listing.
3. **Seller Fulfilment & Area Configuration:** Sellers configure pickup/delivery availability, service areas, and delivery fees.
4. **Checkout-Gated Single-Seller COD Ordering:** Cart review, checkout authentication gate, 1-seller-per-order enforcement, fulfilment/fee selection, and COD order submission with preserved order item snapshots.
5. **Order Routing & Status Tracking:** Backend exposes seller options/fees, routes placed orders, enables seller accept/reject decisions and status updates, and exposes order tracking to customers.
6. **Verified-Order Review Gating & Seller Ranking:** Backend enforces verified-order gating for reviews and performs seller ranking calculations, paired with Admin ranking oversight/controls.
7. **Marketplace Administration & Governance:** Admins verify sellers, moderate marketplace activity and reviews, resolve disputes, manage platform categories and areas, and oversee seller ranking controls—without imposing pre-publish approval bottlenecks on seller custom items. Ownership and administration of the global product library remain `OPEN/TBD`.

#### Planned / Out-of-Scope Capabilities
8. **Urdu-First Voice-Assisted Cart Proposal (`APPROVED` as Planned):** Spoken item capture, live catalogue/stock matching, clarification dialogue, and customer cart approval under strict non-autonomy guardrails.
9. **Platform-Owned Rider Delivery (`APPROVED` as Outside Launch Scope):** Future rider delivery assignment and tracking.

---

### D. What Remains Undefined (`OPEN/TBD`)

All operational rules, workflows, and detailed technical behaviors remain **`OPEN/TBD`**, including:

1. **MVP Inclusion Boundary for Planned Voice Capability:** Whether Section 5 (`Voice Shopping Interface` + `Voice-Assisted Shopping Pipeline`) is strictly post-launch Phase 2 or required in any form for initial launch/demonstration.
2. **Location & "Nearby Seller" Mechanics:** How Faisalabad discovery and seller service areas are modeled (predefined area/neighborhood lists, GPS coordinates + radius, or hybrid).
3. **Delivery Execution at Launch:** How sellers fulfil delivery orders operationally without platform-owned riders (seller-arranged delivery vs. external courier vs. customer coordination), and what delivery tracking states exist.
4. **Authentication & Role Model:** Exact `Supabase Auth` login method (Phone OTP, Email/Password, or both), whether one account can hold both Customer and Seller roles, mode-switching rules in Flutter, and Admin account provisioning.
5. **Catalogue Ownership & Structure (`APPROVED` Hybrid Direction — Sub-Details `OPEN/TBD`):**
   - *`APPROVED` Baseline:* Hybrid catalogue model combining a predefined global product library (vegetables + fruits, eggs, spices, everyday items) with full seller freedom to add/remove listings, create custom products without global-library pre-existence or approval bottlenecks, customize names/photos/prices/units/availability, and assign categories—strictly separating global library, seller listings, categories, and historical order item snapshots.
   - *Remaining `OPEN/TBD` Details:* **Ownership and administration of the global product library** (who seeds, curates, and updates its contents); exact initial category hierarchy and whether sellers can create new categories or only pick from Admin-defined categories; standardized unit vocabulary vs. free-text units (important for unit-normalized price comparison, e.g., per kg vs. 250g vs. dozen); and whether/how popular custom seller products can later be promoted or linked to the global library.
6. **Cart Behavior Under 1-Seller-Per-Order Rule:** What happens when a customer adds items from a second seller (e.g., blocked with prompt, cart replacement confirmation, or multi-cart draft—any prior cart replacement ideas are **not `APPROVED`**).
7. **Inventory & Stock Handling:** Whether stock is tracked as exact numeric quantities or availability toggles, when/whether stock is deducted or reserved (at placement vs. seller acceptance vs. manual seller update), and handling out-of-stock items mid-checkout.
8. **Order Routing, Lifecycle & Completion Rules:** Exact order states, seller acceptance timeouts/SLAs, cancellation rules (customer & seller), and **how order completion is verified for both delivery orders and pickup orders** (any prior order completion ideas are **not `APPROVED`**).
9. **Verified-Order Review Completion Rule:** Exact completion rule required to unlock verified reviews for **both delivery and pickup** orders, plus review format (rating, text, photos), edit/time windows, and moderation actions.
10. **Seller Verification & Onboarding:** Required `seller docs` in `Supabase Storage`, verification checklist, approval/rejection flows, and ongoing seller management/suspension rules.
11. **Seller Ranking & Admin Controls:** Ranking algorithm inputs/weights, update cadence, and exact scope of Admin *"ranking controls"* (e.g., weights, manual overrides, featured boosts, or penalty adjustments).
12. **COD Failure & Dispute Resolution:** What constitutes a dispute, who can raise one, evidence/workflow for resolution, and handling COD non-payment, rejection at door, or produce quality complaints.
13. **Non-Functional & Operational Requirements:** Notification channels (push, SMS, in-app), currency/localization (English/Urdu/Roman Urdu in core UI), image constraints, concurrency, and audit logging.

---

### E. Potential Assumptions & Quality Safeguards Requiring Validation (`PROPOSED`)

These analytical assumptions and lightweight safeguards are flagged as **`PROPOSED`** and must be explicitly confirmed or adjusted before designing workflows or schemas:

1. **Core Launch MVP Scope (`PROPOSED`):** The initial Faisalabad launch MVP consists of Layers 1–4 (`Customer Mode`, `Seller Mode`, `React Web Dashboard`, `Python FastAPI Backend`, `Supabase Auth/PostgreSQL/Storage`), while Section 5 (Voice) is Phase 2 and Platform Riders remain out of launch scope.
2. **Seller-Arranged Delivery (`PROPOSED`):** At launch, when delivery is selected, the Local Vegetable Seller is responsible for executing delivery within their configured service areas and fees.
3. **Currency (`PROPOSED`):** All marketplace prices and delivery fees are denominated in Pakistani Rupees (PKR).
4. **Cross-Seller Price Comparison Anchor (`PROPOSED`):** Direct apples-to-apples cross-seller price comparison is anchored on listings linked to the **global product library** (with comparable units), while **custom seller products** remain browsable and searchable in shop storefronts and category/keyword searches without blocking seller publishing.
5. **Lightweight Quality & Data-Integrity Safeguards (`PROPOSED` — No Approval Bottlenecks):**
   - *Input & Price Integrity:* Require non-empty product name, valid category assignment, positive price (> 0), and explicit selling unit before publishing a seller listing.
   - *Soft-Delete / Archival Protection:* Removing a product from a seller's shop archives/deactivates the seller listing rather than physically deleting referenced history, ensuring historical order item snapshots and global library entries stay intact.
   - *Duplicate Nudging (Non-Blocking):* Suggest matching global library items when a seller types a custom product name, reducing accidental fragmentation while still letting the seller proceed with a custom item if desired.
   - *Post-Publish Moderation:* Allow Admin moderation/delisting of prohibited, counterfeit, or misclassified listings after publication rather than gating seller edits behind pre-approval queues.

---

### F. Dependencies Between Upcoming Deliverables

1. **`00_DISCOVERY_BASELINE.md`** → establishes verified facts (`APPROVED`), assumptions (`PROPOSED`), and unresolved decisions (`OPEN/TBD`).
2. **Scope & Core Business Rules Resolution** → resolves Batch 1 & Batch 2 `OPEN/TBD` items so downstream artifacts do not embed conflicting assumptions.
3. **Actors & User Journeys** → depends on finalized auth/role model, location/discovery model, hybrid catalogue sub-rules, cart behavior, and pickup/delivery/voice scope.
4. **Detailed Workflows & State Machines** → depends on User Journeys + resolved rules for order lifecycle, completion verification (delivery & pickup), stock handling, seller verification, disputes, and ranking.
5. **Functional & Non-Functional Requirements (FR/NFR)** → formalizes approved workflows and adds quality, security, performance, and localization constraints.
6. **MVP Definition & Prioritization** → locks exact v1 build scope against FRs.
7. **Complete PRD** → consolidates approved scope, journeys, workflows, FR/NFRs, and acceptance criteria.
8. **Technical Architecture** → translates PRD + approved stack (Flutter, React, FastAPI, Supabase) into module, auth, storage, and deployment architecture.
9. **Database Design & ERD** → depends on finalized entities, area model, hybrid catalogue boundaries, stock representation, and order/review states from the PRD.
10. **API Specifications** → depends on FastAPI endpoints aligned to PRD workflows and PostgreSQL schema.
11. **Remaining UML, Architecture & System Diagrams** → sequence, state-machine, deployment, and component diagrams derived from approved PRD, ERD, and APIs.
12. **Implementation Plan & Development Documentation** → milestones, environment configuration, and verification plan.

---

### G. Proposed Sequential Product Discovery Workflow (`PROPOSED`)

1. **Step 1 (Current):** Review and approve `00_DISCOVERY_BASELINE.md` and answer **Batch 1** (6 foundational decisions below).
2. **Step 2:** Resolve **Batch 2** operational rules (order lifecycle & completion rules for delivery/pickup, cart conflict behavior, stock tracking, seller verification, ranking & disputes).
3. **Step 3:** Produce **Actors & User Journeys**.
4. **Step 4:** Produce **Detailed Workflows & Business Rules**.
5. **Step 5:** Produce **Functional & Non-Functional Requirements** and **MVP Scope Lock**.
6. **Step 6:** Produce **Complete PRD**, followed sequentially by **Technical Architecture → Database Design & ERD → API Specifications → Remaining Diagrams → Implementation Plan**.

---

### H. Architectural Implications of the Approved Hybrid Catalogue Direction (Pre-Schema)

Without designing database tables or columns yet, the `APPROVED` hybrid catalogue model establishes the following structural implications for downstream Architecture, ERD, and API specifications:

1. **Four-Way Domain Separation:** The backend and domain model must maintain distinct boundaries between (a) the **Global Product Library** (canonical reference items), (b) **Seller-Specific Product Listings** (optional link to global item + seller overrides for name, photo, price, unit, availability), (c) **Product Categories** (shared classification taxonomy), and (d) **Historical Order Item Snapshots** (immutable copies of item name, unit, price, and reference metadata captured at checkout).
2. **Optional Reference Coupling (Loose Coupling for Custom Products):** A seller listing must support an *optional* association to a global library product—allowing immediate custom product creation without requiring a global library record first.
3. **Lifecycle & Deletion Isolation:** Deleting/removing a seller listing must only affect active storefront visibility; it must never cascade-delete global library entries or mutate historical order line items, reviews, or dispute records.
4. **Price Comparison & Normalization Boundary:** Cross-seller price comparison endpoints must match cleanly via global library references (and unit compatibility when comparing prices), whereas free-form custom products rely on keyword/category search without false-positive cross-seller merging.
5. **Media Storage Separation:** `Supabase Storage` organization must distinguish canonical global library assets from seller-uploaded product photos so seller updates or removals do not corrupt shared assets.
6. **Future Voice Pipeline Readiness:** When Section 5 (Urdu-first Voice Pipeline) is later integrated, its *"Live Matching vs. Selected Seller's Catalogue & Stock"* step will query the seller's active listings (capturing seller-specific custom names, aliases, units, and availability), rather than assuming every seller only sells fixed global items.

---

## 3. Important Assumptions

- The approved `Overall Product Ecosystem` diagram (PNG + Mermaid source) and explicit Product Owner decisions recorded in this document form the current baseline.
- Ecosystem interactions and capabilities shown in the diagram are **not** treated as finalized user journeys or business workflows.
- Historical references (PWA direction, prior order completion concepts, prior cart replacement ideas) remain excluded from `APPROVED` scope unless newly confirmed.

---

## 4. Open Issues & Next Discovery Activity

**Exact Next Discovery Activity:** Approve `00_DISCOVERY_BASELINE.md` and answer **Batch 1 (6 Foundational Decisions)** below before moving to Batch 2 operational rules and User Journeys:

1. **Voice Capability in MVP Scope:** Is **Section 5 (Voice-Assisted Shopping)** strictly excluded from the initial Faisalabad launch MVP (Phase 2), or must any part of it be built in the initial MVP/demonstration?
   - *Impact on Product Design:* Determines whether MVP user journeys, FastAPI endpoints, Flutter screens, and sprint milestones must accommodate audio streaming, ASR/NLU latency, and clarification dialogues from day one, or keep only clean extension seams.
2. **Location & "Nearby Seller" Discovery Model:** For Faisalabad launch, should nearby discovery and seller service areas use **predefined Faisalabad zones/neighborhoods**, **GPS coordinates + radius**, or **both**?
   - *Impact on Product Design:* Directly shapes the guest browsing UX, seller area-setup UI, PostgreSQL query approach (zone tags vs. geospatial radius), and how delivery fees are matched to customer locations.
3. **Launch Delivery Responsibility:** With no platform-owned riders at launch, is it confirmed that when a customer selects **Delivery**, the **Local Vegetable Seller** is solely responsible for arranging and completing delivery?
   - *Impact on Product Design:* Defines order status transitions, whether Seller Mode needs delivery dispatch/contact details, customer tracking expectations (status-based vs. live GPS), and how delivery disputes are attributed.
4. **Authentication Method (`Supabase Auth`):** Which primary authentication method should be used for Customer checkout, Seller login, and Admin login (**Phone Number + OTP**, **Email + Password**, or **both/role-specific**)?
   - *Impact on Product Design:* Governs checkout friction (guest-to-auth conversion rate), SMS/OTP provider cost & dependency, account recovery flows, and whether one identity can access both Customer and Seller modes in the single Flutter app.
5. **Hybrid Catalogue Quality & Data-Integrity Safeguards:** Should the `PROPOSED` lightweight safeguards (mandatory name/price/unit/category, non-blocking duplicate suggestion, soft-delete/archival to protect order history, post-publish moderation) be adopted?
   - *Impact on Product Design:* Establishes minimum validation rules in Seller Mode, archival behavior in the backend/storage layer, and post-publish moderation without introducing seller onboarding bottlenecks.
6. **Category & Standard Selling Unit Governance:** Should product categories and standard selling units come from Admin-maintained lists (with appropriate custom/fallback options where needed)?
   - *Impact on Product Design:* Determines whether cross-seller price comparisons can reliably normalize unit prices (e.g., PKR/kg vs. 500g) and keep storefront navigation consistent without restricting sellers' custom offerings.

---

## 5. Approval Status

- **Hybrid Catalogue Direction:** `APPROVED` (Product Owner decision recorded).
- **Overall `00_DISCOVERY_BASELINE.md` Document:** `APPROVED` (Explicitly approved by the Product Owner).

---

## 6. Recommended Filename and Folder Location

- `docs/00_DISCOVERY_BASELINE.md` *(updated in workspace)*
