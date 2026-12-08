# 01_MASTER_PRODUCT_RULEBOOK.md — Sabzi Wala Master Product Rulebook

**Document Version:** 1.0  
**Status:** Master Consolidated Product Rulebook (`APPROVED` Decisions + `PENDING` Items Explicitly Separated)  
**Source Authority Hierarchy:** (1) Latest Explicit Product Owner Approvals (30 Foundational Decisions & Operational Rules) → (2) Previously Approved Operational Policies → (3) `docs/00_DISCOVERY_BASELINE.md` & Approved Overall Product Ecosystem Diagram → (4) Architectural Proposals (explicitly marked `PROPOSED`).

---

## 1. Document Purpose and Authority

### 1.1 Purpose
This Master Product Rulebook is the single authoritative product, business-rule, and requirements reference for **Sabzi Wala**. It consolidates all approved foundational decisions, operational lifecycle policies, timers, exceptions, and ecosystem architecture constraints into an implementation-ready specification for product stakeholders, UI/UX designers, Flutter and React frontend developers, Python FastAPI backend engineers, and QA engineers.

### 1.2 Authority & Conflict-Resolution Rules
1. **Priority Order:**
   - **Tier 1 (Highest):** Latest explicitly approved decisions (the 30 Foundational Decisions and approved technical/product scope updates).
   - **Tier 2:** Previously approved operational rules, lifecycle timers, and exception thresholds.
   - **Tier 3:** `docs/00_DISCOVERY_BASELINE.md` and the approved `Overall Product Ecosystem` diagram (`Revised_Mermaid_Source_Code_554d27ac.txt` / `Overall_Product_Ecosystem_fe2638a9.png`).
   - **Tier 4 (Lowest):** Architect recommendations, which are never authoritative unless explicitly approved and are always tagged `PROPOSED`.
2. **Conflict Resolution Log (Tier 1 Overrides Applied):**
   - **Client Application Topology (`D-29` & Latest Context vs. Tier 3 Diagram):** The earlier ecosystem diagram depicted a single Flutter mobile app with role-based Customer Mode and Seller Mode. **Tier 1 overrides this:** Sabzi Wala will ship **separate Customer and Seller Flutter applications** with **linked accounts and role switching**.
   - **Authentication Method (`D-04` vs. Tier 3 Open Issue):** Email/password authentication for all roles initially (no mandatory paid SMS OTP) is now `APPROVED`.
   - **Catalogue Category & Unit Control (`D-06`, `D-22` vs. Tier 3 Diagram Admin Controls):** Sellers control their shop categories and selling units supported by a preloaded common vegetable catalogue and can suggest global products for Admin approval. Admin retains post-publication moderation and global library approval authority.
   - **Voice & Location Scope (`D-01`, `D-02`, `D-28` vs. Tier 3 Open Issues):** Urdu voice shopping is explicitly post-core-marketplace; English + Urdu marketplace UI/content support is required; location uses a hybrid GPS + manual model.
3. **Rule Integrity Markers:**
   - `APPROVED`: Confirmed by Product Owner or approved baseline.
   - `PROPOSED`: Architect recommendation awaiting confirmation.
   - `PENDING BUSINESS DECISION` (`PBD-xx`): Unresolved business rule or ambiguous policy/timer edge case.
   - `PENDING TECHNICAL SPECIFICATION` (`PTS-xx`): Implementation design detail requiring engineering specification.

---

## 2. Product Vision and Objectives

### 2.1 Vision
Digitize neighborhood fresh-produce commerce in Pakistan—starting with **vegetables in Faisalabad**—by connecting local households with nearby local vegetable sellers through transparent pricing, flexible pickup or seller-managed delivery, reliable Cash on Delivery (COD) execution, and trust-backed accountability.

### 2.2 Core Objectives
1. **Low-Friction Local Discovery:** Enable customers to discover nearby sellers and compare prices without mandatory upfront login (`ECO`, `D-02`, `D-11`).
2. **Seller Autonomy Without Chaos:** Empower local sellers with fast onboarding from a preloaded common vegetable catalogue while preserving full control over shop listings, prices, units, stock modes, and service areas (`D-05`, `D-06`, `D-23`).
3. **Predictable COD & Order Accountability:** Enforce clear order state transitions, response timers, stock reservation upon acceptance, independent payment tracking, and a post-handover issue-reporting window (`D-09`, `D-13`, `D-14`, `OP-01`–`OP-09`).
4. **Future-Ready Foundation:** Keep core launch lean (zero commission, no platform rider fleet, no paid SMS OTP, no voice AI in v1) while structuring domain boundaries for future monetization, Urdu voice shopping, additional categories, and multi-city expansion (`D-01`, `D-03`, `D-04`, `D-15`, `D-30`).

---

## 3. Launch Scope and Exclusions

### 3.1 Lifecycle Phase Separation (`APPROVED` Direction)
| Capability Area | MVP (Faisalabad Launch) | Post-Launch Enhancements | Long-Term Expansion |
|---|---|---|---|
| **Geography & Categories** | Faisalabad first; vegetables first (with sellers able to add uncommon/adjacent items in own shops) (`D-06`, `D-30`) | Expanded preloaded global categories (fruits, eggs, spices, everyday items) (`ECO`, `D-30`) | Additional cities across Pakistan (`D-30`) |
| **Client Apps** | Separate Customer Flutter App, Seller Flutter App, React Admin Web Dashboard (`D-29`, `ECO`) | Cross-app UX refinements, deep-linked role switching enhancements | Future Platform Rider App (`ECO`) |
| **Authentication** | Email/password via Supabase Auth, persistent sessions, remembered email (`D-04`) | Optional phone OTP / secondary recovery (`PENDING BUSINESS DECISION`) | Biometric / SSO options |
| **Payments & Revenue** | Cash on Delivery (COD) only; 0% commission (`D-14`, `D-15`) | Configurable fee/commission/subscription plans (`D-15`) | Digital wallets / online payment gateways (`ECO` future) |
| **Fulfilment** | Seller-managed delivery (seller-defined areas & fees) + Customer pickup (`D-03`, `D-12`, `D-16`) | Scheduled slot optimization & route hints | Platform-owned rider fleet & live GPS rider tracking (`ECO` Out of Launch Scope) |
| **Catalogue** | Preloaded common vegetable library, seller custom items, seller suggestions to global library, soft-delete, duplicate warnings (`D-05`, `D-06`, `D-22`, `D-23`) | Bulk CSV/price tools, promoted global items | Automated price-index analytics |
| **Orders & Operations** | Immediate & scheduled orders, 1 seller/cart, order modifications before prep, all approved timers (`D-07`, `D-19`, `D-20`, `OP-01`–`OP-09`) | Saved favorites / quick reorder | Multi-seller split checkout (if ever approved) |
| **Language & Voice** | English and Urdu marketplace text support (`D-28`) | **Urdu-first Voice Shopping** (separated service with strict guardrails) (`D-01`, `ECO`) | Multi-dialect voice / AI smart baskets |
| **Notifications** | Push notifications & in-app notifications (`D-24`) | Rich operational alerts & digest | Optional SMS/WhatsApp alerts if budget permits |

### 3.2 Explicit Launch Exclusions
- **No Platform-Owned Riders:** Sabzi Wala does not employ, dispatch, or manage delivery riders at launch (`D-03`, `ECO`).
- **No Mandatory Paid SMS OTP:** Launch authentication uses email/password only (`D-04`).
- **No Online Payment Gateway / In-App Wallet:** Launch payment is COD only (`D-14`).
- **No Commission Deductions:** Launch revenue model charges 0% commission (`D-15`).
- **No Voice Shopping in Core MVP:** Urdu voice shopping is built only after core marketplace functionality works (`D-01`, `D-28`).
- **No Multi-Seller Single Checkout Cart:** Carts strictly enforce 1 seller per cart (`D-07`).

---

## 4. Target Users and Stakeholder Roles

| Role | Primary Application | Core Responsibilities | Authentication Gate |
|---|---|---|---|
| **Guest Customer** | Customer Flutter App | Browse nearby sellers by GPS or manual Faisalabad area, inspect catalogues, compare standardized prices, view fulfilment fees (`ECO`, `D-02`). | None (guest access) |
| **Registered Customer** | Customer Flutter App | Place immediate/scheduled COD orders, manage cart, confirm delivery, report issues/disputes, submit verified reviews, manage linked account (`D-04`, `D-13`, `D-18`, `D-26`, `D-27`, `D-29`). | Required at checkout & account actions (`ECO`, `D-04`) |
| **Local Seller** | Seller Flutter App | Complete onboarding verification, manage shop availability/hours/vacation, manage catalogue/prices/units/stock, set service areas/fees, accept/reject/modify/fulfil orders, confirm COD cash received (`D-06`, `D-08`, `D-10`, `D-12`, `D-14`, `D-16`, `D-21`). | Required + basic verification before selling (`D-04`, `D-10`) |
| **Operational Admin** | React Web Dashboard | Verify sellers, moderate post-publication listings/reviews, approve seller-suggested global products, handle order escalations, COD discrepancies, and complaints/disputes (`D-10`, `D-18`, `D-22`, `D-25`, `D-26`). | Admin credentials (`D-04`, `D-25`) |
| **Super-Admin** | React Web Dashboard | All Operational Admin capabilities plus role/permission management for operational admins, platform configuration (commission/monetization toggles, city/category expansion, global safeguards), and final enforcement actions (`D-15`, `D-25`, `D-30`). | Super-Admin credentials (`D-04`, `D-25`) |
| **Future Platform Rider** | Future Rider Interface | *Excluded from launch* (`D-03`, `ECO`). | Out of launch scope |

---

## 5. Complete Register of 30 Foundational Decisions (`APPROVED`)

| ID | Decision Summary | Impact Area | Status |
|---|---|---|---|
| **D-01** | Urdu voice shopping is planned **after** core marketplace functionality works. | Scope, Voice AI | `APPROVED` |
| **D-02** | Hybrid GPS and manual customer location and service-area model. | Discovery, Location | `APPROVED` |
| **D-03** | Seller-managed delivery or customer pickup; no platform-owned rider fleet at launch. | Fulfilment | `APPROVED` |
| **D-04** | Email/password auth for everyone initially; no mandatory paid SMS OTP; persistent sessions, remembered email, convenient returning-user login; never store plaintext passwords. | Auth, Security | `APPROVED` |
| **D-05** | Catalogue safeguards: (a) product name, price, unit, and category required before publishing; (b) soft deletion to preserve historical orders; (c) duplicate product warnings; (d) post-publication moderation. | Catalogue, Integrity | `APPROVED` |
| **D-06** | Seller-controlled categories and units, supported by a preloaded common vegetable catalogue; sellers can add uncommon products which remain in their shops until manually removed. | Catalogue, Seller | `APPROVED` |
| **D-07** | Shopping cart: one seller per cart; ask customer confirmation before clearing existing cart when switching sellers. | Cart, Checkout | `APPROVED` |
| **D-08** | Inventory: support both numerical stock tracking and simple available/unavailable modes. | Inventory | `APPROVED` |
| **D-09** | Stock reservation: reserve stock **after** seller accepts an order (not at cart/placement). | Inventory, Orders | `APPROVED` |
| **D-10** | Seller onboarding: basic verification before enabling selling, with additional verification where necessary. | Onboarding, Trust | `APPROVED` |
| **D-11** | Seller discovery ranking: combined distance, availability, ratings, and reliability. | Discovery, Ranking | `APPROVED` |
| **D-12** | Seller service areas: seller-defined areas plus optional distance restrictions. | Location, Delivery | `APPROVED` |
| **D-13** | Order completion: seller marks delivered; customer confirmation and issue-reporting mechanism. | Orders, Trust | `APPROVED` |
| **D-14** | COD reconciliation: seller confirms cash received; customer can report discrepancies; admin investigates. | Payments, Disputes | `APPROVED` |
| **D-15** | Initial revenue model: no commission initially; keep architecture configurable for future monetization. | Monetization | `APPROVED` |
| **D-16** | Delivery charges: seller-defined, including free delivery. | Pricing, Delivery | `APPROVED` |
| **D-17** | Unavailable products: customer approval required for changes, plus optional substitution preferences. | Orders, Exceptions | `APPROVED` |
| **D-18** | Feedback: ratings, reviews, complaints, evidence, and admin dispute resolution. | Trust, Moderation | `APPROVED` |
| **D-19** | Support both immediate and scheduled orders. | Orders, Scheduling | `APPROVED` |
| **D-20** | Order modifications allowed until preparation begins, subject to seller approval. | Orders, Changes | `APPROVED` |
| **D-21** | Seller availability controls: manual toggle, opening hours, temporary closure, and vacation mode. | Seller Operations | `APPROVED` |
| **D-22** | Sellers can suggest global products; admin approves them. | Global Catalogue | `APPROVED` |
| **D-23** | Global product updates must not unexpectedly overwrite seller-specific information, prices, or inventory; preserve seller control and version tracking. | Catalogue, Versioning | `APPROVED` |
| **D-24** | Push notifications and in-app notifications initially. | Notifications | `APPROVED` |
| **D-25** | Super-admin and separate operational admin roles. | Governance, RBAC | `APPROVED` |
| **D-26** | Order-specific complaints, tracking, evidence, and admin escalation. | Complaints, Support | `APPROVED` |
| **D-27** | Account management: password changes, deletion requests, location permissions, activity history, and security controls. | Account, Privacy | `APPROVED` |
| **D-28** | English and Urdu marketplace support; Urdu voice shopping remains a later feature. | Localization, Language | `APPROVED` |
| **D-29** | Separate customer and seller applications with linked accounts and role switching. | Client Apps, Auth | `APPROVED` |
| **D-30** | Vegetables first, Faisalabad first; architecture ready for additional categories and cities. | Scalability, Scope | `APPROVED` |

---

## 6. Customer Application Requirements (Flutter)

- **Platform:** Dedicated Customer Flutter mobile application (`D-29`).
- **Guest Experience (`ECO`):** Customers browse nearby sellers, inspect catalogues, compare prices on linked global products, select pickup/delivery options, and view delivery fees without signing in.
- **Location Controls (`D-02`, `D-27`):** Grant GPS permission for auto-location or manually choose/pin a Faisalabad area/address; manage location permissions in account settings.
- **Discovery & Search (`D-11`, `D-28`):** View ranked nearby sellers based on distance, availability, ratings, and reliability; search and browse in **English and Urdu**.
- **Cart & Checkout (`D-04`, `D-07`, `D-16`, `D-17`, `D-19`):**
  - Single-seller cart with explicit confirmation modal before clearing when adding from a different seller.
  - Select fulfilment mode (**Delivery** or **Pickup**), view exact seller-defined delivery fee (or Rs. 0 free delivery), choose **Immediate** or **Scheduled** slot, and set **optional substitution preferences**.
  - Auth gate at checkout using email/password (`D-04`).
- **Order Tracking & Interactions (`D-13`, `D-17`, `D-20`, `D-26`, `OP-01`–`OP-09`):**
  - Track separate **Order Status**, **Delivery/Fulfilment Status**, and **Payment Status**.
  - Request order cancellation (free before preparation; seller/admin escalation workflow during preparation).
  - Request order modification prior to preparation start.
  - Respond within **10 minutes** to seller unavailable-item notifications (`OP-05`).
  - Confirm order delivery/receipt (or allow timer completion) and submit issues within the **2-hour issue-reporting window** (`OP-06`).
  - Submit verified ratings/reviews and order-specific complaints with evidence (`D-18`, `D-26`).
- **Linked Account Switching (`D-29`):** Switch seamlessly to the Seller Flutter app if the user's account is linked to an approved seller profile.

---

## 7. Seller Application Requirements (Flutter)

- **Platform:** Dedicated Seller Flutter mobile application (`D-29`).
- **Onboarding & Verification (`D-10`):** Register/link account, submit basic verification details/documents (`Supabase Storage`), and pass Admin review before store activation; fulfill additional verification requests if flagged.
- **Storefront Availability Controls (`D-21`):** Manage live availability via (1) manual open/closed toggle, (2) recurring weekly opening hours, (3) temporary closure (e.g., short break/restock), and (4) vacation mode (scheduled date range).
- **Service Area & Delivery Pricing (`D-03`, `D-12`, `D-16`):** Configure supported Faisalabad service areas, optional maximum delivery distance radius, pickup availability, and delivery charges (including free delivery).
- **Catalogue & Inventory Management (`D-05`, `D-06`, `D-08`, `D-22`, `D-23`):**
  - Import from the preloaded common vegetable library or add custom/uncommon products directly.
  - Manage shop-level categories, selling units, custom names, photos, prices, and stock mode (**numerical stock** or **available/unavailable** toggle).
  - Respond to non-blocking duplicate warnings; soft-delete listings; suggest new products for the global library; review global library updates without forced overwrites.
- **Order Fulfilment & Timers (`D-09`, `D-13`, `D-14`, `D-17`, `D-20`, `OP-01`–`OP-09`):**
  - Accept or reject new orders within **15 minutes** (`OP-01`); stock reserves upon acceptance (`D-09`).
  - Approve or decline customer modification requests prior to preparation (`D-20`).
  - Flag unavailable items and propose substitutions/adjustments (`D-17`).
  - Respond to preparation-stage cancellation requests within **5 minutes** (`OP-03`), and dispatch interception requests within **5 minutes** (`OP-04`).
  - Execute delivery or prepare pickup (`D-03`), mark order delivered/handed over (`D-13`), confirm **COD cash received** (`D-14`), and report failed handovers with evidence (`OP-09`).
- **Linked Account Switching (`D-29`):** Switch to Customer Flutter app via linked account.

---

## 8. Admin Dashboard Requirements (React Web)

- **Platform:** React Web Dashboard (`ECO`, Section 5).
- **Role-Based Admin Access (`D-25`):** Separate **Super-Admin** and **Operational Admin** accounts with distinct permissions (Section 20).
- **Seller Verification & Lifecycle (`D-10`, `ECO`):** Review seller onboarding submissions and stored `seller docs`, approve/reject/request additional verification, suspend or reinstate sellers.
- **Catalogue & Global Library Governance (`D-05`, `D-22`, `D-23`):**
  - Review and approve/reject seller-suggested global products (`D-22`).
  - Publish versioned updates to the global product library without overwriting seller-customized attributes (`D-23`).
  - Execute post-publication moderation on seller listings (hide/delist violating items, manage reported duplicates) (`D-05`).
- **Order Escalation, COD & Dispute Resolution (`D-14`, `D-18`, `D-26`, `OP-03`, `OP-09`):**
  - Handle preparation-stage cancellation escalations (`OP-03`).
  - Investigate COD cash discrepancies (`D-14`), order-specific complaints with uploaded evidence (`D-26`), and reviews (`D-18`).
  - Review customer accounts triggering the **3 verified customer-caused failed handovers within 30 days** flag (`OP-09`)—manual decision required, never auto-ban.
- **Platform Configuration (`D-15`, `D-25`, `D-30`):** Manage Faisalabad area definitions, future category/city registries, and configurable revenue/commission settings (set to 0% initially, Super-Admin gated).

---

## 9. Authentication and Account Management

| Policy Area | Approved Rule / Specification | Traceability |
|---|---|---|
| **Auth Provider** | `Supabase Auth` verified by `Python FastAPI Backend`. | `ECO` |
| **Launch Auth Method** | Email + Password for all users (Customer, Seller, Admin). **No mandatory paid SMS OTP at launch.** | `D-04` |
| **Password Security** | Never store plaintext passwords; delegate hashing/salting to Supabase Auth; enforce password complexity and secure password change flows. | `D-04`, `D-27` |
| **Session UX** | Provide secure persistent sessions (refresh tokens), remembered login email on client device, and fast returning-user login. | `D-04` |
| **Guest vs. Auth Gate** | Customers browse freely as guests; auth is enforced at checkout, order tracking, complaints, reviews, and account settings. | `ECO` |
| **Linked Accounts & Role Switching** | A single user identity can link Customer and Seller profiles across the separate Customer and Seller Flutter apps with role-switching navigation. | `D-29` |
| **Account Management** | Users can change password, manage location permissions, view account activity history, review security controls, and submit account deletion requests. | `D-27` |

- `PENDING BUSINESS DECISION` (`PBD-01`): Exact account deletion behavior when a user has active/open orders, unresolved COD discrepancies, or historical tax/audit order records (e.g., block deletion until open orders settle, then anonymize PII while retaining order snapshots).
- `PENDING TECHNICAL SPECIFICATION` (`PTS-01`): Cross-app token/deep-link handoff mechanism between the separate Customer and Seller Flutter applications when switching roles (`D-29`).

---

## 10. Location and Service-Area Policies

1. **Hybrid Customer Location (`D-02`):**
   - Customers may allow device GPS to auto-detect coordinates and resolve their Faisalabad neighborhood/zone, OR manually select an area/pin a location on a map/list without granting continuous GPS access.
2. **Seller Service Areas & Distance Restrictions (`D-12`):**
   - Sellers select specific Faisalabad service areas they deliver to and may optionally set a maximum delivery distance radius (in km) from their shop location.
   - Pickup orders are available to customers regardless of delivery area, provided the customer views the shop's pickup address/area (`PENDING BUSINESS DECISION` `PBD-02`: whether pickup shops have a max discovery radius).
3. **Seller Discovery & Ranking (`D-11`):**
   - Nearby eligible sellers are ranked using a composite score combining: (a) **Distance** to customer, (b) **Current Availability** (open/hours/temp-closed/vacation), (c) **Customer Ratings**, and (d) **Operational Reliability** (acceptance rate, on-time fulfilment, low cancellation/dispute rate).
   - `PENDING BUSINESS DECISION` (`PBD-03`): Exact weighting formula for distance, availability, ratings, and reliability, plus whether closed/vacation sellers appear grayed-out at the bottom or hidden by default.
4. **Faisalabad Launch & Expansion (`D-30`):**
   - Launch area taxonomy is scoped to Faisalabad; area/city entities must include a city identifier so new cities can be activated without schema rewrites.

---

## 11. Global and Seller-Specific Catalogue Governance

The hybrid catalogue architecture strictly separates four entities (`ECO` / `00_DISCOVERY_BASELINE.md`, `D-05`, `D-06`, `D-22`, `D-23`):

1. **Global Product Library:** Preloaded initially with common vegetables (`D-06`). Serves as canonical matching anchor for cross-seller price comparison and quick seller onboarding.
2. **Seller-Specific Product Listings:** Each shop's active/archived products. A listing *may* link to a Global Product (`global_product_id` nullable) or be a completely custom seller product (`D-06`).
3. **Product Categories & Selling Units:** Seller-controlled on their shop listings (`D-06`), assisted by system defaults.
4. **Historical Order Item Snapshots:** Immutable copy of item name, unit, price, quantity, and global/listing IDs saved at order placement so future edits or soft-deletions never alter past orders (`D-05`).

### Governance & Versioning Rules
- **Suggesting Global Products (`D-22`):** Sellers can submit a custom product (or suggestion form) as a candidate for the Global Product Library. Operational/Super Admin reviews and approves/rejects it.
- **No Unexpected Overwrites (`D-23`):** When a Global Product is updated (e.g., new reference photo, canonical Urdu/English name, version bump), the system **must not silently overwrite** any seller's customized product name, description, photo, price, unit, or inventory.
  - Sellers retain control via **version tracking** (e.g., seller listing records linked global version; seller receives an optional notification/prompt to adopt updated global metadata or keep their local override).
- **Mandatory Catalogue Safeguards (`D-05`):**
  1. **Pre-Publish Completeness:** Name, price (> 0), selling unit, and category are mandatory before a listing can be published (`D-05`).
  2. **Soft Deletion:** Removing a product marks the seller listing as deleted/archived; it never hard-deletes historical order records or global library items (`D-05`).
  3. **Duplicate Warnings:** Non-blocking duplicate detection warns a seller if a similar item already exists in the global library or their own shop (`D-05`).
  4. **Post-Publication Moderation:** Sellers publish immediately without pre-approval queues; Admins can hide, flag, or delist violating listings post-publication (`D-05`).

> **Real-World Example:** Seller A imports *"Potato (Aloo)"* (Global v1) and sets price `PKR 120/kg` and local photo. Later, Admin updates Global *"Potato"* to v2 with a sharper reference image. Seller A's price, custom title *"Desi Naya Aloo"*, and photo remain untouched (`D-23`); Seller A simply sees a non-destructive *"Global info updated (v2)"* notice if they wish to sync reference metadata. Meanwhile, Seller B adds custom *"Fresh Mint Chutney Bundle"* (not in global library), publishes immediately (`D-06`), and optionally clicks *"Suggest to Global Library"* (`D-22`).

---

## 12. Product, Category, Unit and Inventory Policies

1. **Seller-Controlled Categories & Units (`D-06`):**
   - Sellers can organize products into their shop categories and specify selling units (e.g., `kg`, `500g`, `250g`, `dozen`, `piece`, `bundle/gaddi`).
   - Preloaded defaults simplify setup; uncommon products stay in the seller's shop until manually removed (`D-06`).
   - `PENDING BUSINESS DECISION` (`PBD-04`): How cross-seller price comparison normalizes seller-defined custom unit strings (e.g., structured unit dropdown + custom fallback vs. free-text normalization) and how Seller-controlled categories interact with the Admin Dashboard's category controls shown in the Ecosystem Diagram.
2. **Dual Inventory Modes (`D-08`):**
   - Per listing, a seller chooses either:
     - **Numerical Stock Mode:** Tracks exact integer/decimal unit count (e.g., `25 kg` remaining). Decrements upon order acceptance (`D-09`) and auto-marks unavailable at `0`.
     - **Simple Availability Mode:** Binary `Available` / `Unavailable` toggle (`D-08`). Seller manually toggles unavailability.
3. **Stock Reservation Timing (`D-09`):**
   - Stock is **NOT** deducted when a customer places items in a cart or submits an unaccepted order.
   - Stock is **reserved/deducted only after the Seller accepts the order** (`D-09`).
   - If multiple customers submit orders for limited numerical stock before seller acceptance, acceptance is first-come-first-served; if stock becomes insufficient at acceptance time, the seller must adjust/mark items unavailable via the Unavailable Items flow (`D-17`).
   - If an accepted order is later cancelled before dispatch/handover, reserved numerical stock is restored (`PROPOSED` safeguard—confirm in `PBD-05`).

---

## 13. Shopping Cart and Checkout

1. **One Seller Per Cart (`D-07`):**
   - A cart may contain items from only one seller at any time.
   - If a customer with items from Seller A attempts to add an item from Seller B, the Customer App must display an explicit prompt: *"Your cart contains items from [Seller A]. Clear cart and start a new one with [Seller B]?"* Only after explicit confirmation does the cart clear and add Seller B's item.
2. **Checkout Prerequisites:**
   - Guest user must authenticate via Email/Password before placing an order (`ECO`, `D-04`).
   - Delivery orders require a selected address/pin inside the seller's active service area/radius (`D-12`).
   - Pickup orders display the seller's pickup location and hours.
   - Shop must be open/available for the chosen mode (Immediate now, or valid future Scheduled slot) (`D-19`, `D-21`).
3. **Order Options at Checkout:**
   - Fulfilment type: `Delivery` (with seller-defined delivery fee or `PKR 0` Free Delivery) or `Pickup` (`D-03`, `D-16`).
   - Timing: `Immediate` or `Scheduled` (`D-19`).
   - Payment: `Cash on Delivery (COD)` (`D-14`).
   - Optional Substitution Preference (`D-17`): Customer selects preference (e.g., *"Ask me before substituting"*, *"Allow seller to suggest similar item"*, *"Cancel unavailable item only"*—exact option labels `PENDING BUSINESS DECISION` `PBD-06`).
4. **Price & Snapshot Integrity:**
   - Checkout validates live prices, availability, delivery fee, and seller availability immediately before order creation, and writes immutable **Order Item Snapshots** (`D-05`).

---

## 14. Order Lifecycle and State Transitions

Per Section 4, **Order Status**, **Payment Status**, and **Delivery/Fulfilment Status** must remain strictly separate state dimensions.

### 14.1 Order Status States (Core Lifecycle)
| Order State | Meaning | Triggered By | Next Valid States |
|---|---|---|---|
| `PLACED` *(Pending Seller Response)* | Order submitted by customer; awaiting seller acceptance (`OP-01` 15-min timer active). | Customer Checkout | `ACCEPTED`, `REJECTED`, `EXPIRED_NO_RESPONSE`, `CANCELLED` |
| `AWAITING_CUSTOMER_ITEM_APPROVAL` | Seller flagged 1+ items unavailable / proposed change (`D-17`, `OP-05` 10-min timer active). | Seller (at acceptance or prep) | `ACCEPTED`, `CANCELLED` |
| `ACCEPTED` *(Confirmed / Pre-Prep)* | Seller accepted order; numerical stock reserved (`D-09`); customer may request free cancellation (`OP-02`) or modification (`D-20`). | Seller Accept / Customer Approves Change | `MODIFICATION_REQUESTED`, `PREPARING`, `CANCELLED` |
| `MODIFICATION_REQUESTED` | Customer requested item/quantity change before prep (`D-20`). | Customer | `ACCEPTED`, `CANCELLED` |
| `PREPARING` | Seller started packing/preparing order; free cancel ends (`OP-03` 5-min/15-min cancel rule applies). | Seller | `CANCELLATION_REQUESTED`, `READY_FOR_PICKUP`, `OUT_FOR_DELIVERY` |
| `CANCELLATION_REQUESTED` | Customer requested prep-stage cancellation (`OP-03`) or dispatch interception (`OP-04`). | Customer | `CANCELLED`, `ADMIN_ESCALATED`, `PREPARING`, `OUT_FOR_DELIVERY` |
| `ADMIN_ESCALATED` | Prep cancellation unresolved after 5-min seller window (`OP-03`); 15-min escalation/auto-cancel timer active. | System Timer | `CANCELLED`, `PREPARING` |
| `READY_FOR_PICKUP` | Pickup order packed and ready at seller shop (`D-03`). | Seller | `HANDED_OVER` / `DELIVERED_PENDING_CONFIRM`, `FAILED_HANDOVER` |
| `OUT_FOR_DELIVERY` | Seller dispatched delivery order (`D-03`). | Seller | `CANCELLATION_REQUESTED` (dispatch interception `OP-04`), `DELIVERED_PENDING_CONFIRM`, `FAILED_HANDOVER`, `DELAYED_MISSED_SLOT` |
| `DELIVERED_PENDING_CONFIRM` | Seller marked delivered/handed over (`D-13`). Customer can confirm early or report issue (`OP-06`). | Seller | `COMPLETED` |
| `COMPLETED` | Order confirmed by customer (early) or finalized after handover (`OP-06`). Note: 2-hour issue-reporting window remains active post-early confirmation (`OP-06`). | Customer / System | Terminal (issue/complaint & review may still occur within policy windows) |
| `REJECTED` | Seller explicitly declined order before acceptance. | Seller | Terminal |
| `EXPIRED_NO_RESPONSE` | Seller did not respond within 15 minutes (`OP-01`). | System Timer | Terminal |
| `CANCELLED` | Order cancelled (by customer, seller, system timeout, or admin). Requires structured Cancellation Reason (Section 15.3). | Customer / Seller / Admin / System | Terminal |
| `FAILED_HANDOVER` | Delivery or pickup handover failed (e.g., customer unreachable / refused at door / seller no-show). Triggers `OP-09` tracking if verified customer-caused. | Seller / Admin | Terminal (or `PENDING BUSINESS DECISION` re-attempt) |

### 14.2 Separate Payment Status States (COD)
| Payment State | Meaning | Updated By |
|---|---|---|
| `COD_PENDING` | Cash payment due upon handover/delivery (`D-14`). | System (on order creation) |
| `COD_COLLECTED` | Seller confirmed cash received (`D-14`). | Seller |
| `DISCREPANCY_REPORTED` | Customer reported cash amount/change/payment discrepancy (`D-14`). | Customer |
| `UNDER_ADMIN_INVESTIGATION` | Operational/Super Admin investigating COD discrepancy (`D-14`). | Admin |
| `RESOLVED_ADJUSTED` / `RESOLVED_CONFIRMED` | Admin closed COD discrepancy after investigation (`D-14`). | Admin |
| `NOT_APPLICABLE_CANCELLED` | Order cancelled or rejected before payment collection. | System |

### 14.3 Separate Delivery / Fulfilment Status States
| Delivery State | Applicable Fulfilment | Meaning |
|---|---|---|
| `NOT_STARTED` | Both | Order placed/accepted; packing or dispatch not yet started. |
| `AWAITING_PICKUP` | Pickup | Packed and awaiting customer arrival at shop. |
| `DISPATCHED_BY_SELLER` | Delivery | Seller (or seller's staff) en route to customer (`D-03`). |
| `MISSED_SLOT_REVISED_ETA` | Delivery (or Slot) | Promised slot missed; revised ETA issued with customer cancellation option (`OP-07`). |
| `HANDED_OVER` | Both | Seller marked goods delivered / picked up (`D-13`). |
| `FAILED_ATTEMPT` | Both | Handover failed; reason & evidence logged (`OP-09`). |

---

## 15. Cancellation, Rejection and Timeout Policies

### 15.1 Master Operational Timer Register (`APPROVED` Rules & Clarification Flags)
| Timer ID | Rule Name | Duration | Trigger & Scope | Expiry / Outcome | Clarification Status |
|---|---|---|---|---|---|
| **OP-01** | Seller Response Deadline | **15 minutes** | Starts when customer submits an order (`PLACED`). | If seller neither accepts nor rejects within 15 min, order expires/cancels automatically. | `PENDING BUSINESS DECISION` (`PBD-07`): For **scheduled orders** placed hours/days ahead (or outside current opening hours), confirm whether the 15-min timer starts immediately at placement or at shop opening. |
| **OP-02** | Customer Free Cancellation | Until Prep Starts | Customer cancels in `PLACED` or `ACCEPTED` (pre-preparation). | Immediate free cancellation; reserved stock (if `ACCEPTED`) is released. | `APPROVED` (Clear). |
| **OP-03** | Preparation-Stage Cancellation | **5 min** (Seller) + **15 min** (Admin escalation / auto-cancel) | Customer requests cancellation while order is in `PREPARING`. | Seller has 5 min to accept/respond. If no response, escalates to Admin (`ADMIN_ESCALATED`), followed by 15-min admin resolution window or automatic cancellation. | `PENDING BUSINESS DECISION` (`PBD-08`): Confirm exact behavior if Seller *rejects* cancellation during the 5-min window (proceeds vs. escalates to Admin) and whether 15-min escalation auto-cancels at T+20 min total or T+15 min from escalation. |
| **OP-04** | Dispatch Interception Acknowledgement | **5 minutes** | Customer requests cancellation right as/after seller initiates dispatch (`OUT_FOR_DELIVERY`). | Seller has 5 minutes to acknowledge whether dispatch can be intercepted/stopped. | `PENDING BUSINESS DECISION` (`PBD-09`): Define exact expiry outcome if seller does not acknowledge within 5 minutes (e.g., escalates to Admin vs. proceeds as non-cancellable in-transit) and cutoff rule after dispatch. |
| **OP-05** | Unavailable-Item Response | **10 minutes** | Seller flags item(s) unavailable and sends change/substitution proposal (`D-17`). | Customer has 10 minutes to approve/reject; if no response within 10 minutes, triggers **full order cancellation**. | `PENDING BUSINESS DECISION` (`PBD-10`): Clarify whether 10-min countdown applies identically to scheduled orders and if seller can send partial-fulfilment changes before vs. after `ACCEPTED`. |
| **OP-06** | Early Confirmation & Issue-Reporting Window | **2 hours** | Customer taps early confirmation after Seller marks delivered (`D-13`). | Early confirmation marks order `COMPLETED` immediately, **but the 2-hour issue-reporting window remains open**. | `PENDING BUSINESS DECISION` (`PBD-11`): Clarify whether the 2-hour clock starts from *Seller marks delivered* or *Customer early confirmation*, and what auto-completes the order if customer takes no action. |
| **OP-07** | Missed Delivery Slot | Immediate upon miss | Delivery fails to arrive within promised slot/ETA. | System/Seller must provide **Revised ETA** and offer customer a **free cancellation option**. | `PENDING BUSINESS DECISION` (`PBD-12`): Define exact grace threshold (e.g., 0 min vs. 15 min past slot end) before slot is flagged as missed. |
| **OP-08** | Separate State Dimensions | Continuous | Order status, payment status, and delivery status. | Updating one state dimension must never corrupt or overwrite the others without explicit rule mapping. | `APPROVED` (Clear). |
| **OP-09** | Customer Failed Handover Threshold | **3 within 30 days** | Verified customer-caused failed handover (`FAILED_HANDOVER`). | Triggers **Admin Account Review** — **NOT an automatic ban**. | `PENDING BUSINESS DECISION` (`PBD-13`): Define verification criteria for "customer-caused" (evidence/admin review) and available Admin review actions (warning, temporary COD restriction, ban). |

### 15.2 Seller Rejection Rules
- Sellers may reject an order before acceptance (`PLACED`) with a mandatory structured reason (e.g., shop closing soon, item out of stock, outside delivery coverage, excessive load).
- Repeated unresponded timeouts (`OP-01`) or high rejection rates feed into the Seller Reliability score (`D-11`).

### 15.3 Mandatory Cancellation Reason Taxonomy (`APPROVED` Distinction)
Every cancellation must record **Actor** (`Customer`, `Seller`, `Admin`, `System`) and **Reason Code**, separate from Order State (`Section 4`):
- `CUS_CHANGED_MIND_PRE_PREP`
- `CUS_PREP_CANCEL_APPROVED` / `CUS_PREP_CANCEL_TIMEOUT`
- `CUS_DISPATCH_INTERCEPTED`
- `CUS_REJECTED_UNAVAILABLE_CHANGE` / `CUS_NO_RESPONSE_UNAVAILABLE_TIMEOUT` (`OP-05`)
- `CUS_MISSED_DELIVERY_SLOT` (`OP-07`)
- `SEL_OUT_OF_STOCK` / `SEL_SHOP_CLOSED_UNAVAILABLE` / `SEL_DELIVERY_UNABLE`
- `SYS_SELLER_RESPONSE_TIMEOUT` (`OP-01`)
- `ADM_DISPUTE_OR_MODERATION_CANCEL`

---

## 16. Delivery, Pickup and Scheduling

1. **Fulfilment Modes (`D-03`, `D-16`):**
   - **Seller-Managed Delivery:** Seller arranges transport/staff, sets delivery fee (PKR 0 or positive fee per area/order), and updates `OUT_FOR_DELIVERY` → `DELIVERED_PENDING_CONFIRM`.
   - **Customer Pickup:** Zero delivery fee; seller marks `READY_FOR_PICKUP`, customer collects from shop, seller marks handed over (`D-13`).
   - `PENDING BUSINESS DECISION` (`PBD-14`): Confirm pickup completion verification rule (seller mark + customer confirm + 2-hour window, or pickup handover code/PIN) and unclaimed pickup timeout policy.
2. **Immediate vs. Scheduled Orders (`D-19`):**
   - **Immediate Orders:** Fulfilled ASAP during seller's active open hours.
   - **Scheduled Orders:** Customer selects a future date/time window supported by the seller's opening hours (`D-21`).
   - `PENDING BUSINESS DECISION` (`PBD-15`): Define scheduled order advance horizon (e.g., today + next 2 days), slot granularity (e.g., 1-hour / 2-hour windows), cutoff lead time, and whether numerical stock for scheduled orders is reserved at acceptance (`D-09`) or held until prep.
3. **Pre-Preparation Modifications (`D-20`):**
   - Customers may request item/quantity modifications until preparation begins (`ACCEPTED` state only), subject to seller approval (`D-20`).
   - `PENDING BUSINESS DECISION` (`PBD-16`): Seller response timer for modification requests and whether additions (increasing COD total) are allowed alongside quantity reductions/removals.

---

## 17. COD and Payment Reconciliation

1. **Cash on Delivery (COD) Only (`D-14`):** No online pre-payment at launch. Total COD due = Item Subtotal + Seller Delivery Fee (`D-16`) + Configurable Platform Fee (currently `PKR 0`, `D-15`).
2. **Dual Confirmation & Discrepancy Handling (`D-14`):**
   - Seller confirms exact cash collected (`COD_COLLECTED`), independent of Order Completion (`OP-08`).
   - Customer views recorded payment status and may report a cash discrepancy (e.g., overcharged, wrong change, marked paid when cancelled, or paid but marked unpaid) within the issue window (`D-14`, `OP-06`).
   - Discrepancies shift Payment Status to `DISCREPANCY_REPORTED` → `UNDER_ADMIN_INVESTIGATION`, with evidence upload (`D-18`, `D-26`) and Admin resolution (`D-14`).
3. **Failed Handovers (`OP-09`):** If delivery/pickup fails because the customer refused COD or was unavailable, Seller logs `FAILED_HANDOVER` with evidence. After Admin verification, 3 verified customer-caused failures in 30 days trigger Admin Review (not an automatic ban).

---

## 18. Ratings, Reviews and Complaint Management

1. **Verified-Order Review Gating (`ECO`, `D-18`):**
   - Only customers with a completed/delivered verified order may submit a star rating and text/photo review for that order's seller (`ECO`, `D-18`).
   - Reviews factor into seller discovery ranking (`D-11`) and are subject to post-publication Admin moderation (`ECO`, `D-18`).
2. **Order-Specific Complaints & Evidence (`D-18`, `D-26`, `OP-06`):**
   - Customers can raise order-specific complaints (e.g., spoiled/rotten vegetables, wrong weight/unit, missing item, late handover, COD mismatch) during the **2-hour issue-reporting window** (`OP-06`) and attach photo/text evidence (`D-18`, `D-26`).
   - Unresolved complaints escalate to Operational/Super Admin for investigation and dispute resolution (`D-25`, `D-26`).
   - `PENDING BUSINESS DECISION` (`PBD-17`): Specify whether Admin dispute resolutions at launch include seller-agreed cash/replacement remedies only (since platform holds no escrow funds under COD) and whether late complaints beyond 2 hours are blocked or routed as non-priority support tickets.

---

## 19. Notifications and Communication

1. **Launch Channels (`D-24`):** **Push Notifications** and **In-App Notifications** only at launch (no mandatory SMS notifications, aligning with `D-04`).
2. **Mandatory Event Triggers:**
   - **Customer:** Order accepted/rejected/expired (`OP-01`), unavailable-item 10-min action prompt (`OP-05`), modification approved/declined (`D-20`), prep cancellation outcome (`OP-03`), missed slot revised ETA (`OP-07`), ready for pickup / out for delivery / marked delivered (`D-13`), COD discrepancy & complaint status updates (`D-14`, `D-26`).
   - **Seller:** New order alert (with 15-min countdown `OP-01`), modification request (`D-20`), prep-stage cancel alert (5-min countdown `OP-03`), dispatch interception alert (5-min countdown `OP-04`), customer confirmation / issue reported (`OP-06`), global product approval/update notice (`D-22`, `D-23`), verification status change (`D-10`).
   - **Admin:** New seller verification queue, prep-stage cancellation escalation (`OP-03`), global product suggestion (`D-22`), flagged listing/review, COD discrepancy / order dispute escalation (`D-14`, `D-26`), 3-failed-handover review trigger (`OP-09`).
3. **Bilingual Support (`D-28`):** Notifications must support English and Urdu templates based on user language preference.

---

## 20. Admin Permissions and Moderation

### 20.1 Role Permission Matrix (`D-25` & `ECO`)
| Capability | Operational Admin | Super-Admin |
|---|---|---|
| Review & approve/reject Seller Verification (`D-10`) | Yes | Yes |
| Request additional Seller verification (`D-10`) | Yes | Yes |
| Suspend / reactivate Seller accounts | `PENDING BUSINESS DECISION` (`PBD-18`) | Yes |
| Post-publication listing & review moderation (`D-05`, `D-18`) | Yes | Yes |
| Approve/reject Seller global product suggestions (`D-22`) | Yes | Yes |
| Publish Global Product Library updates (`D-23`) | Yes (or Super-Admin per `PBD-18`) | Yes |
| Resolve prep cancel escalations, COD discrepancies & disputes (`D-14`, `D-26`, `OP-03`) | Yes | Yes |
| Review 3-failed-handover customer flags (`OP-09`) | Yes (review/warn; ban gated per `PBD-18`) | Yes |
| Manage Faisalabad areas, categories & ranking controls (`ECO`, `D-30`) | Limited (`PBD-18`) | Yes |
| Create/revoke Operational Admin accounts & permissions (`D-25`) | No | Yes |
| Configure future commission/monetization & new cities (`D-15`, `D-30`) | No | Yes |

- `PENDING BUSINESS DECISION` (`PBD-18`): Finalize exact boundary between Operational Admin and Super-Admin for permanent bans, global catalogue edits, and ranking overrides.

---

## 21. Privacy and Security Requirements

1. **Credential & Session Security (`D-04`, `D-27`):**
   - Passwords must never be stored or logged in plaintext; handled via `Supabase Auth` cryptographic hashing.
   - Persistent sessions use secure token storage (`FlutterSecureStorage` / platform keystore) with explicit sign-out and session revocation on password change (`D-27`).
2. **Backend Authorization Boundary (`ECO`):**
   - `Python FastAPI Backend` validates `Supabase Auth` JWT tokens and enforces role-based access (`Customer`, `Verified Seller`, `Operational Admin`, `Super-Admin`) on every protected endpoint.
3. **Sensitive Seller Docs & Evidence Protection (`ECO`, `D-10`, `D-26`):**
   - Seller verification documents and complaint evidence stored in `Supabase Storage` must use private buckets and short-lived signed URLs accessible only to the owning user and authorized Admins.
4. **Account Activity & Deletion Controls (`D-27`):**
   - Users can view recent login/security activity history, change passwords, manage device location permissions, and submit account deletion requests (`PBD-01` governs archival/anonymization).
5. **PII Minimization:** Customer phone/address details are shared with a Seller only for an active, accepted/placed order and masked or restricted after order completion/dispute closure (`PROPOSED` privacy safeguard).

---

## 22. Search and Language Requirements

1. **Bilingual Marketplace (`D-28`):**
   - Both Customer and Seller Flutter apps (and customer/seller notifications) must support **English** and **Urdu** (`D-28`), including proper Right-to-Left (RTL) layout mirroring when Urdu is selected.
   - Product search must match both English and Urdu product names (and common Roman-Urdu transliterations/aliases on global library items where configured—`PROPOSED`).
2. **Search & Comparison Scope (`D-06`, `D-11`, `ECO`):**
   - Customers can search by product name, category, or seller shop name within their active location/service area.
   - Standardized price comparison groups sellers offering the same **Global Product Library** item (`D-06`, `D-23`); seller custom items appear in shop storefronts and keyword/category search results.

---

## 23. Future AI and Urdu Voice Capabilities (Post-MVP)

1. **Sequencing (`D-01`, `D-28`):** Voice shopping is **strictly Post-Launch**—only built after core marketplace ordering, seller operations, and admin workflows work reliably.
2. **Approved Ecosystem Architecture (`ECO` Section 5):**
   - Separated **Voice-Assisted Shopping Pipeline (Urdu First)**: (1) Audio capture & Urdu ASR → (2) Product & quantity entity extraction → (3) Live matching vs. selected seller's active catalogue & stock → (4) Clarification loop for ambiguity or out-of-stock → (5) Proposed cart returned to Customer Flutter app for explicit review and approval.
3. **Strict Non-Autonomy Guardrails (`ECO`):**
   - Voice pipeline **cannot place orders independently**.
   - Voice pipeline **cannot invent prices, products, quantities, or stock**.
4. **MVP Readiness Seam:** Backend catalogue APIs and Flutter cart models must expose structured seller-listing endpoints (including Urdu names/units/live stock) so the separated voice service can integrate without rewriting core commerce (`D-01`, `D-23`).

---

## 24. Revenue Model and Future Monetization

1. **Launch Model (`D-15`):** **Zero commission (0%)** and zero platform fee at launch to maximize Faisalabad seller onboarding and customer adoption.
2. **Configurable Future Readiness (`D-15`):** Order financial records and pricing configurations must include explicit, versioned placeholders/fields (e.g., `platform_fee_amount`, `commission_rate_bps`, `commission_amount`) defaulting to `0`, configurable by **Super-Admin** (`D-25`) for future percentage commission, flat per-order fee, or seller subscription tiers without breaking historical order accounting.

---

## 25. Scalability and Future Expansion

1. **Category Expansion (`D-30`):** While Faisalabad launch focuses on **vegetables first** (with sellers free to list uncommon items in their shops per `D-06`), the global library, category taxonomy, and unit models are designed to expand seamlessly into fruits, dairy/eggs, spices, and household groceries (`D-30`).
2. **Geographic Expansion (`D-30`):** Location entities (`city` → `area/zone`) and seller service-area configs must be city-scoped rather than hardcoded to Faisalabad, enabling rollout to additional Pakistani cities via Admin configuration (`D-30`).
3. **Future Rider Fleet Seam (`ECO`, `D-03`):** Keeping `Delivery Status` independent of `Order Status` (`OP-08`) allows a future `Platform Rider Interface` to plug into delivery assignment/tracking later without altering core order or COD logic.

---

## 26. Business Rules and Exception Handling Summary

| Rule ID | Business Rule / Exception | Resolution / Action | Traceability |
|---|---|---|---|
| **BR-01** | Single-seller cart conflict | Prompt customer to confirm clearing existing cart before adding new seller's item. | `D-07` |
| **BR-02** | Seller ignores new order | Auto-expire/cancel after 15 minutes (`EXPIRED_NO_RESPONSE`); log for reliability score. | `OP-01`, `D-11` |
| **BR-03** | Seller accepts order with numerical stock | Reserve/decrement ordered quantity at acceptance; prevent overselling. | `D-08`, `D-09` |
| **BR-04** | Item becomes unavailable before/during prep | Seller marks unavailable & proposes change/substitution; customer has 10 min to approve or full order cancels. | `D-17`, `OP-05` |
| **BR-05** | Customer cancels before preparation | Immediate free cancellation; release reserved numerical stock. | `OP-02` |
| **BR-06** | Customer cancels during preparation | 5-min seller response window → 15-min admin escalation / auto-cancellation. | `OP-03` |
| **BR-07** | Customer cancels right at dispatch | 5-min dispatch interception acknowledgement window for seller. | `OP-04` |
| **BR-08** | Delivery slot missed | Provide revised ETA + customer free cancellation option. | `OP-07` |
| **BR-09** | Early customer delivery confirmation | Marks order `COMPLETED` immediately, while preserving the 2-hour issue-reporting window. | `OP-06`, `D-13` |
| **BR-10** | Seller removes product from shop | Soft-delete listing; preserve historical order snapshots and global library product. | `D-05` |
| **BR-11** | Global product updated by Admin | Never overwrite seller-customized name, photo, price, unit, or stock; track version. | `D-23` |
| **BR-12** | Customer fails 3 handovers in 30 days | Trigger manual Admin account review—never automatic ban. | `OP-09` |
| **BR-13** | COD cash discrepancy | Keep Payment Status separate (`OP-08`); customer reports discrepancy; Admin investigates with evidence. | `D-14`, `D-26` |

---

## 27. Functional Requirements

### 27.1 Customer Application (`FR-CUS`)
| ID | Requirement | Phase | Traceability | Status |
|---|---|---|---|---|
| **FR-CUS-001** | Browse nearby sellers, catalogues, prices, and fulfilment fees as a guest without login. | MVP | `ECO` | `APPROVED` |
| **FR-CUS-002** | Set discovery location via GPS auto-detection or manual Faisalabad area/pin selection. | MVP | `D-02` | `APPROVED` |
| **FR-CUS-003** | View sellers ranked by distance, availability, ratings, and reliability. | MVP | `D-11` | `APPROVED` |
| **FR-CUS-004** | Search products/sellers and switch app UI between English and Urdu (with RTL). | MVP | `D-28` | `APPROVED` |
| **FR-CUS-005** | Compare prices across nearby sellers for items linked to the Global Product Library. | MVP | `ECO`, `D-06` | `APPROVED` |
| **FR-CUS-006** | Enforce 1-seller-per-cart; ask explicit confirmation before clearing cart on seller switch. | MVP | `D-07` | `APPROVED` |
| **FR-CUS-007** | Authenticate via Email/Password at checkout (or account screen) with persistent session and remembered email. | MVP | `D-04`, `ECO` | `APPROVED` |
| **FR-CUS-008** | Select Delivery (with seller fee/free delivery) or Pickup, plus Immediate or Scheduled slot. | MVP | `D-03`, `D-16`, `D-19` | `APPROVED` |
| **FR-CUS-009** | Specify optional item substitution preferences at checkout. | MVP | `D-17` | `APPROVED` |
| **FR-CUS-010** | Place COD order and track separate Order, Delivery, and Payment statuses in real time/refresh. | MVP | `D-14`, `OP-08` | `APPROVED` |
| **FR-CUS-011** | Request order modifications prior to preparation start (subject to seller approval). | MVP | `D-20` | `APPROVED` |
| **FR-CUS-012** | Cancel orders freely before preparation; submit prep-stage cancel or dispatch interception requests. | MVP | `OP-02`, `OP-03`, `OP-04` | `APPROVED` |
| **FR-CUS-013** | Approve or reject unavailable-item substitutions/changes within 10 minutes. | MVP | `D-17`, `OP-05` | `APPROVED` |
| **FR-CUS-014** | View revised ETA and exercise cancellation option when a delivery slot is missed. | MVP | `OP-07` | `APPROVED` |
| **FR-CUS-015** | Confirm order delivery early while retaining access to the 2-hour issue-reporting window. | MVP | `D-13`, `OP-06` | `APPROVED` |
| **FR-CUS-016** | Submit verified-order ratings/reviews and order-specific complaints/COD discrepancies with evidence. | MVP | `D-14`, `D-18`, `D-26` | `APPROVED` |
| **FR-CUS-017** | Receive push and in-app notifications for order, timer, and complaint updates. | MVP | `D-24` | `APPROVED` |
| **FR-CUS-018** | Manage password, location permissions, activity history, security controls, and account deletion request. | MVP | `D-27` | `APPROVED` |
| **FR-CUS-019** | Switch to linked Seller Flutter application via linked account role switching. | MVP | `D-29` | `APPROVED` |
| **FR-CUS-020** | Speak Urdu grocery items via Voice Shopping Interface to review/approve a proposed cart. | Post-Launch | `D-01`, `D-28`, `ECO` | `APPROVED` (Post-MVP) |

### 27.2 Seller Application (`FR-SEL`)
| ID | Requirement | Phase | Traceability | Status |
|---|---|---|---|---|
| **FR-SEL-001** | Register/sign in via Email/Password with persistent sessions and remembered email. | MVP | `D-04` | `APPROVED` |
| **FR-SEL-002** | Submit basic verification details and documents (`Supabase Storage`) before selling is enabled; submit additional verification when requested. | MVP | `D-10`, `ECO` | `APPROVED` |
| **FR-SEL-003** | Configure shop availability via manual open/close toggle, opening hours, temporary closure, and vacation mode. | MVP | `D-21` | `APPROVED` |
| **FR-SEL-004** | Configure Faisalabad service areas, optional max delivery distance radius, pickup availability, and delivery fees (including free). | MVP | `D-03`, `D-12`, `D-16` | `APPROVED` |
| **FR-SEL-005** | Browse preloaded common vegetable catalogue and add/customize listings in own shop. | MVP | `D-06` | `APPROVED` |
| **FR-SEL-006** | Create custom/uncommon products with seller-controlled categories, units, names, photos, and prices (mandatory fields enforced). | MVP | `D-05`, `D-06` | `APPROVED` |
| **FR-SEL-007** | Receive non-blocking duplicate product warnings when creating listings similar to existing global/shop items. | MVP | `D-05` | `APPROVED` |
| **FR-SEL-008** | Soft-delete shop listings without affecting global products or historical order snapshots. | MVP | `D-05` | `APPROVED` |
| **FR-SEL-009** | Suggest new products to the Global Product Library for Admin approval. | MVP | `D-22` | `APPROVED` |
| **FR-SEL-010** | Review global library updates with version tracking without automatic overwrite of seller prices/info/inventory. | MVP | `D-23` | `APPROVED` |
| **FR-SEL-011** | Manage product stock using either numerical stock quantities or simple available/unavailable toggles. | MVP | `D-08` | `APPROVED` |
| **FR-SEL-012** | Accept or reject incoming immediate/scheduled orders within 15 minutes; reserve numerical stock on acceptance. | MVP | `D-09`, `D-19`, `OP-01` | `APPROVED` |
| **FR-SEL-013** | Approve or reject customer pre-preparation order modification requests. | MVP | `D-20` | `APPROVED` |
| **FR-SEL-014** | Flag unavailable items and trigger customer substitution/change approval (`OP-05`). | MVP | `D-17`, `OP-05` | `APPROVED` |
| **FR-SEL-015** | Respond to preparation-stage cancellations within 5 minutes and dispatch interceptions within 5 minutes. | MVP | `OP-03`, `OP-04` | `APPROVED` |
| **FR-SEL-016** | Update delivery/pickup fulfilment statuses, issue revised ETA on missed slots, and mark orders delivered/handed over. | MVP | `D-03`, `D-13`, `OP-07` | `APPROVED` |
| **FR-SEL-017** | Confirm COD cash received (`COD_COLLECTED`) and report/submit evidence for customer failed handovers. | MVP | `D-14`, `OP-09` | `APPROVED` |
| **FR-SEL-018** | View customer ratings, respond/provide evidence on complaints/COD disputes, and manage bilingual shop content (EN/UR). | MVP | `D-18`, `D-26`, `D-28` | `APPROVED` |
| **FR-SEL-019** | Receive push and in-app alerts, manage account security/deletion, and switch to linked Customer app. | MVP | `D-24`, `D-27`, `D-29` | `APPROVED` |

### 27.3 Admin Dashboard (`FR-ADM`)
| ID | Requirement | Phase | Traceability | Status |
|---|---|---|---|---|
| **FR-ADM-001** | Authenticate into React Web Dashboard with RBAC separating Super-Admin and Operational Admin roles. | MVP | `D-04`, `D-25`, `ECO` | `APPROVED` |
| **FR-ADM-002** | Review seller verification submissions/documents; approve, reject, request additional verification, or suspend sellers. | MVP | `D-10`, `ECO` | `APPROVED` |
| **FR-ADM-003** | Perform post-publication moderation on seller product listings and customer reviews. | MVP | `D-05`, `D-18` | `APPROVED` |
| **FR-ADM-004** | Review, approve, or reject seller-suggested global products and publish versioned Global Library updates. | MVP | `D-22`, `D-23` | `APPROVED` |
| **FR-ADM-005** | Handle escalated preparation-stage cancellation requests within operational SLA. | MVP | `OP-03` | `APPROVED` |
| **FR-ADM-006** | Investigate and resolve COD cash discrepancies and order-specific complaints using uploaded evidence. | MVP | `D-14`, `D-18`, `D-26` | `APPROVED` |
| **FR-ADM-007** | Review customer accounts flagged for 3 verified failed handovers in 30 days and record manual decisions (no auto-ban). | MVP | `OP-09` | `APPROVED` |
| **FR-ADM-008** | Manage Faisalabad service area definitions, category/ranking controls (`ECO`), and operational admin permissions (Super-Admin only). | MVP | `D-25`, `D-30`, `ECO` | `APPROVED` |
| **FR-ADM-009** | Configure commission/monetization rates (default 0% at launch) and activate new categories/cities (Super-Admin only). | Post-Launch Ready (Schema/Config in MVP) | `D-15`, `D-30` | `APPROVED` |

### 27.4 Core System / Backend Rules (`FR-SYS`)
| ID | Requirement | Phase | Traceability | Status |
|---|---|---|---|---|
| **FR-SYS-001** | Maintain strict separation of Global Library, Seller Listings, Categories/Units, and immutable Order Item Snapshots. | MVP | `D-05`, `D-23`, `ECO` | `APPROVED` |
| **FR-SYS-002** | Maintain strict separation of Order Status, Payment Status, Delivery Status, and Cancellation Reasons. | MVP | `OP-08`, `Sec 4` | `APPROVED` |
| **FR-SYS-003** | Execute automated server-side timers (`15m` seller accept, `5m+15m` prep cancel, `5m` dispatch intercept, `10m` unavailable item, `2h` issue window). | MVP | `OP-01`–`OP-06` | `APPROVED` |
| **FR-SYS-004** | Track verified customer-caused failed handovers over a rolling 30-day window and flag accounts at count = 3 without auto-banning. | MVP | `OP-09` | `APPROVED` |
| **FR-SYS-005** | Enforce verified-order gating so only delivered/completed order owners can submit reviews. | MVP | `ECO`, `D-18` | `APPROVED` |
| **FR-SYS-006** | Expose separated catalogue/stock endpoints ready for future Urdu Voice Pipeline integration without direct order placement. | Post-Launch Hook | `D-01`, `ECO` | `APPROVED` |

---

## 28. Non-Functional Requirements

| ID | Category | Requirement | Traceability | Status |
|---|---|---|---|---|
| **NFR-001** | Security | Never store, log, or transmit plaintext passwords; enforce TLS in transit and Supabase Auth JWT validation on all FastAPI protected routes. | `D-04`, `D-27` | `APPROVED` |
| **NFR-002** | Security & Privacy | Protect private `seller docs` and complaint evidence with strict access control and signed URLs; log security/account activity history. | `D-26`, `D-27`, `ECO` | `APPROVED` |
| **NFR-003** | Data Integrity | Order placement must create immutable item, price, unit, and fee snapshots; soft-deletion must preserve referential integrity for historical orders. | `D-05`, `D-23` | `APPROVED` |
| **NFR-004** | Concurrency | Stock reservation upon seller acceptance (`D-09`) must use atomic database transactions to prevent overselling numerical inventory under concurrent acceptance. | `D-08`, `D-09` | `APPROVED` |
| **NFR-005** | Reliability (Timers) | Operational timers (5m, 10m, 15m, 2h) must persist server-side so app closure or server restarts do not lose timer expirations. | `OP-01`–`OP-06` | `APPROVED` |
| **NFR-006** | Localization | Customer and Seller Flutter apps must support dynamic switching between English and Urdu (RTL layout, readable Urdu typography, bilingual data fields). | `D-28` | `APPROVED` |
| **NFR-007** | Usability (Auth) | Remember returning email, maintain secure persistent sessions, and enforce guest-to-auth transition smoothly at checkout without losing cart contents. | `D-04`, `ECO` | `APPROVED` |
| **NFR-008** | Performance | Guest catalogue browsing and nearby seller search should load within acceptable mobile thresholds on 3G/4G networks in Faisalabad (`PTS` for exact latency SLA). | `D-30` | `PROPOSED` / `PTS` |
| **NFR-009** | Extensibility | Core schema and API contracts must remain city-agnostic, category-agnostic, commission-configurable (`0%` default), and rider-extensible. | `D-03`, `D-15`, `D-30` | `APPROVED` |
| **NFR-010** | Maintainability | Separate Customer Flutter app, Seller Flutter app, React Admin Dashboard, FastAPI service, and future Voice Pipeline behind versioned API contracts. | `D-29`, `D-01`, `ECO` | `APPROVED` |

---

## 29. Pending Business Decisions (`PENDING BUSINESS DECISION`)

The following unresolved rules and timer edge cases must be confirmed before finalizing Workflows, ERD, and PRD:

| ID | Topic | Unresolved Business Question | Affected Sections |
|---|---|---|---|
| **PBD-01** | Account Deletion Retention | When a user requests account deletion (`D-27`), what happens if they have open orders or unresolved COD disputes, and how is PII anonymized vs. order history retained? | Sec 9, 21 |
| **PBD-02** | Pickup Discovery Scope | Should pickup-only browsing have a maximum discovery radius in Faisalabad or allow city-wide discovery? | Sec 10, 16 |
| **PBD-03** | Seller Ranking Weights & Closed Shops | What relative weights govern distance, availability, ratings, and reliability (`D-11`), and should closed/vacation shops appear grayed-out at the bottom or be filtered out? | Sec 10 |
| **PBD-04** | Seller Categories/Units vs. Price Comparison | How should standardized cross-seller price comparison normalize seller-defined units (`D-06`), and how do seller-created categories map to Admin Dashboard category controls (`ECO`)? | Sec 11, 12 |
| **PBD-05** | Cancelled Order Stock Restoration | Confirm that cancelling an `ACCEPTED` order before handover automatically restores reserved numerical stock (`D-09`). | Sec 12, 15 |
| **PBD-06** | Substitution Preference Options | Define exact selectable customer substitution options at checkout (`D-17`) (e.g., ask first, seller substitutes similar price, remove unavailable item). | Sec 13, 15 |
| **PBD-07** | Scheduled Order 15-Min Timer (`OP-01`) | For scheduled orders placed outside shop hours or days in advance, does the 15-minute seller response deadline start immediately or when the shop opens? | Sec 14, 15 |
| **PBD-08** | Prep-Stage Cancel Path (`OP-03`) | If a seller explicitly *rejects* a preparation-stage cancellation within 5 minutes, does the order continue in preparation or escalate to Admin? Does the 15-min auto-cancel run from request time or escalation time? | Sec 14, 15 |
| **PBD-09** | Dispatch Interception Expiry (`OP-04`) | If a seller does not acknowledge a dispatch interception request within 5 minutes, does the order proceed as non-cancellable in-transit or escalate to Admin? | Sec 14, 15 |
| **PBD-10** | Unavailable-Item Timer Scope (`OP-05`) | Does the 10-minute unavailable-item customer response window apply identically to scheduled orders, and can unavailable flags be raised both before and after `ACCEPTED`? | Sec 14, 15 |
| **PBD-11** | Order Completion & 2-Hour Window Start (`OP-06`) | If a customer does *not* tap early confirmation after seller marks delivered, after what time does the order auto-complete? Does the 2-hour issue window start at seller-marked delivered or at customer early confirmation? | Sec 14, 15 |
| **PBD-12** | Missed Slot Grace Period (`OP-07`) | How many minutes past the delivery ETA/slot end before `MISSED_SLOT_REVISED_ETA` triggers? | Sec 14, 15 |
| **PBD-13** | Failed Handover Verification & Penalties (`OP-09`) | What evidence proves a handover failure is "customer-caused", and what specific actions can Admin take upon 3 failures in 30 days? | Sec 15, 17 |
| **PBD-14** | Pickup Completion & No-Show Policy | How is pickup handover verified (customer app confirm vs. seller-shown pickup PIN/code), and what happens if a customer never picks up a packed COD order? | Sec 16 |
| **PBD-15** | Scheduled Order Horizon & Reservation | Define advance booking horizon, slot lengths, pre-slot cutoff, and whether numerical stock for scheduled orders is reserved at acceptance or closer to slot time. | Sec 12, 16 |
| **PBD-16** | Order Modification Constraints (`D-20`) | What timer governs seller approval of customer modification requests, and can customers add new items or only edit/remove existing items? | Sec 14, 16 |
| **PBD-17** | Verification Tiers & Dispute Remedies | Exact documents required for basic vs. additional seller verification (`D-10`), and exact non-escrow remedies available to Admins in COD disputes (`D-18`, `D-26`). | Sec 4, 8, 18 |
| **PBD-18** | Operational Admin vs. Super-Admin Split | Exact permission split for permanent account bans, global product edits, and seller ranking overrides (`D-25`). | Sec 20 |

---

## 30. Pending Technical Specifications (`PENDING TECHNICAL SPECIFICATION`)

| ID | Area | Technical Detail Requiring Engineering Specification | Affected Components |
|---|---|---|---|
| **PTS-01** | Linked App Auth & Role Switch | Mechanism for sharing/linking Supabase Auth sessions and seamless deep-linked switching between separate Customer and Seller Flutter apps (`D-29`). | Flutter Apps, Supabase Auth |
| **PTS-02** | Server-Side Timer Scheduler | Reliable background job/queue architecture in Python FastAPI (e.g., task worker / DB-backed scheduler) to enforce 5m, 10m, 15m, and 2h timers without drift. | Python FastAPI, PostgreSQL |
| **PTS-03** | Push Notification Infrastructure | Approved push notification delivery transport (e.g., FCM/APNs integration via FastAPI) and token lifecycle management (`D-24`). | FastAPI, Flutter Apps |
| **PTS-04** | Geospatial & Hybrid Area Matching | PostgreSQL geospatial indexing (PostGIS vs. Haversine + zone tables) for hybrid GPS + Faisalabad area discovery and optional radius enforcement (`D-02`, `D-12`). | FastAPI, Supabase PostgreSQL |
| **PTS-05** | Supabase RLS vs. FastAPI Gateway | Boundary between direct Supabase client reads vs. strict FastAPI-mediated API access, JWT verification, and Admin role claims. | FastAPI, Supabase Auth/DB |
| **PTS-06** | Media Storage & Compression | Image size limits, format restrictions, client-side compression, and private/public bucket split in Supabase Storage for product photos, seller docs, and dispute evidence. | Flutter, React, Supabase Storage |
| **PTS-07** | Bilingual & Urdu RTL Rendering | Flutter/React i18n framework, Nastaliq/Naskh Urdu font legibility, mixed EN/UR search indexing, and RTL layout QA (`D-28`). | Flutter Apps, React Dashboard |
| **PTS-08** | Performance & Offline Resilience | P95 latency targets, guest catalogue caching, and low-connectivity retry handling for Faisalabad mobile networks. | Flutter Apps, FastAPI |
| **PTS-09** | Future Voice Pipeline Contract | Internal API/event contract between Flutter Voice UI, separated Urdu ASR/NLU service, and FastAPI live catalogue/stock endpoints (`D-01`, `ECO`). | Future Voice Service, FastAPI |
| **PTS-10** | Global Catalogue Versioning Sync | Exact optimistic concurrency / version diff payload (`version_id`, changed fields) so sellers see global updates without overwrites (`D-23`). | FastAPI, PostgreSQL, Seller App |

---

## 31. Risks, Assumptions and Dependencies

### 31.1 Key Risks
1. **COD Abuse / Fake Orders (Low Auth Friction):** Email/password without SMS OTP (`D-04`) lowers onboarding cost but carries higher fake-account risk than phone OTP; mitigated partly by `OP-09` handover tracking and Seller order acceptance control.
2. **Delivery Tracking Blindness (Seller-Managed):** Without platform riders (`D-03`), live map tracking of delivery is unavailable; delivery reliability depends on accurate seller status updates and `OP-07` missed-slot escalation.
3. **Price Comparison Fragmentation:** Free-form seller units and custom categories (`D-06`) can skew unit price comparisons unless guided by clean defaults (`PBD-04`).
4. **Timer Race Conditions:** Short 5-minute windows (`OP-03`, `OP-04`) on unstable mobile connections can cause state races between seller dispatch and customer cancellation unless FastAPI enforces strict server-side transactional locks.

### 31.2 Validated Assumptions
- All prices and delivery fees are in Pakistani Rupees (PKR).
- Launch payment is strictly COD (`D-14`) with zero platform commission (`D-15`).
- `Python FastAPI Backend` and `Supabase (Auth, PostgreSQL, Storage)` remain the core backend/data stack per the approved Ecosystem Diagram (`ECO`).

### 31.3 Key Dependencies
- Resolving `PBD-01` through `PBD-18` is required before locking **Detailed Workflows**, **ERD/Database Schema**, and **API Specifications**.
- `PTS-01` (cross-app auth linking) and `PTS-02` (timer engine) must be finalized in the **Technical Architecture** deliverable before sprint implementation begins.

---

## 32. Glossary of Important Product Terminology

| Term | Definition in Sabzi Wala |
|---|---|
| **Global Product Library** | Platform-wide curated reference catalogue of common vegetables (and future categories) used to speed up seller setup and enable cross-seller price comparison (`D-06`, `D-22`, `D-23`). |
| **Seller-Specific Listing** | An individual seller's shop item containing their own title, photo, price, unit, category, and stock mode, optionally linked to a Global Product (`D-05`, `D-06`, `D-23`). |
| **Order Item Snapshot** | Immutable copy of product name, unit, unit price, and quantity stored on an order at checkout so later listing edits or soft-deletions do not alter order history (`D-05`). |
| **Soft Deletion** | Deactivating/archiving a seller listing from public storefronts while retaining database records for historical orders and analytics (`D-05`). |
| **Numerical Stock Mode** | Inventory mode tracking exact remaining quantity, decremented upon seller order acceptance (`D-08`, `D-09`). |
| **Simple Availability Mode** | Inventory mode using a binary Available / Unavailable toggle instead of numeric counts (`D-08`). |
| **Seller-Managed Delivery** | Launch delivery model where the Local Seller executes delivery to customer service areas using seller-defined fees, without platform-owned riders (`D-03`, `D-16`). |
| **Verified-Order Review** | A customer rating/review gated to orders confirmed as delivered/completed (`ECO`, `D-18`). |
| **Early Confirmation** | Customer action confirming delivery receipt before auto-completion; completes the order while preserving the 2-hour issue-reporting window (`OP-06`). |
| **Dispatch Interception** | Customer cancellation request made right as the seller initiates delivery, subject to a 5-minute seller acknowledgement window (`OP-04`). |
| **Verified Failed Handover** | A delivery or pickup failure confirmed as caused by the customer; 3 verified occurrences in 30 days trigger Admin review (`OP-09`). |
| **Linked Account Role Switching** | Ability for one user identity to link Customer and Seller profiles and switch between the separate Customer and Seller Flutter apps (`D-29`). |
| **Voice Shopping Guardrails** | Hard constraints forbidding the future Urdu voice pipeline from placing orders autonomously or inventing prices, products, quantities, or stock (`D-01`, `ECO`). |
