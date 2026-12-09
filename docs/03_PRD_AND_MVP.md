# 03_PRD_AND_MVP.md — Sabzi Wala Product Requirements Document & MVP Scope Lock

**Document Version:** 1.2 (Plain-English Readability Pass — Zero Business Rules Changed)  
**Status:** `APPROVED` (Final MVP feature list & business rules locked with your approval)  
**Built From (`APPROVED`):**
- `docs/02_USER_JOURNEYS_AND_ORDER_LIFECYCLE.md` (User journeys, state diagrams & 13-entry timer register)
- *Archived Early Decisions:* `docs/_archive/00_DISCOVERY_BASELINE.md`, `docs/_archive/01_MASTER_PRODUCT_RULEBOOK.md`, `docs/_archive/01a_PBD_RESOLUTIONS.md`

---

## 1. Purpose & Quick Plain-English Cheat Sheet

This document is the single, locked **Product Requirements Document (PRD — the master list of what the app must do)** and **MVP Scope Lock (MVP = Minimum Viable Product, the exact version 1 we are building first)** for **Sabzi Wala**.

- **COD (Cash on Delivery):** Customer pays cash when receiving the order (no online card/wallet payments at launch).
- **RTL (Right-to-Left):** Screen layout flips automatically when Urdu is turned on so Urdu reads naturally right-to-left.
- **RBAC (Role-Based Access Control):** Permission checks separating Customer, Seller, Operational Admin, and Super-Admin.
- **OTP (One-Time Password via SMS):** A paid phone-text code; we skip paid SMS OTP at launch and use Email + Password instead.
- **Atomic Stock Reservation:** An all-or-nothing database step when a seller accepts an order, so two customers can never buy the same last 2 kg of tomatoes.
- **Soft-Delete:** Hiding a deleted shop item from public view while keeping its name and price safely inside past order receipts.
- **Immutable Order Item Snapshot:** A permanent frozen copy of the item name, unit, and price saved at checkout so later shop price edits never change old receipts.
- **ETA Preset (Estimated Time of Arrival Quick Buttons):** Tap buttons like `[30 min]`, `[45 min]`, `[60 min]` so sellers don't have to type delivery time manually.
- **PII (Personally Identifiable Information):** Private personal details like full name, email, and saved home addresses.
- **SLA (Service Level Agreement — Target Deadline/Speed):** Agreed time limit (such as Admin's 15-minute review deadline).
- **Nullable Column:** A database field allowed to stay empty for now (for example, `pickup_code` stays empty in MVP until a Pickup PIN is added later).

---

## 2. Executive Product Summary & Launch Goals

### 2.1 Product Overview
**Sabzi Wala** is a local neighborhood fresh-produce marketplace launching first in **Faisalabad**, starting with **vegetables** (while giving sellers freedom to list uncommon or everyday side items in their own shops). It connects local households with verified neighborhood sellers for **seller-managed delivery** and **customer pickup**, using **Cash on Delivery (COD)**, **0% launch commission (free for sellers at launch)**, and **bilingual English + Urdu** support.

### 2.2 Platform Components (Approved Tech Stack)
| Component | Technology | Plain-English Role |
|---|---|---|
| **Sabzi Wala Mobile App (Customer + Seller Modes)** | Single Unified Flutter App (Android/iOS) | **Customer Mode:** Guest browsing, Faisalabad area/GPS selection, bilingual search & price comparison, 1-seller cart, checkout, live tracking, complaints, verified reviews.<br/>**Seller Mode (Role-Gated):** Shop signup & verification upload, draft setup, hybrid catalogue, stock tracking, opening hours, accepting & fulfilling orders, confirming COD cash; in-app drawer switcher. |
| **Admin Web Dashboard** | React Website | Operational Admin & Super-Admin panels for approving sellers, moderating items/reviews, resolving escalations & cash disputes, and adjusting settings |
| **Core Backend (The Brain)** | Python FastAPI | Runs all business rules, locks stock safely, runs background timers & outbox dispatcher, ranks shops, and blocks unauthorized access |
| **Data & File Services** | Supabase (`Auth`, `PostgreSQL`, `Storage`) | Handles Email/Password login (`Auth`), stores all tables & Haversine coordinates (`PostgreSQL`, PostGIS polygons deferred to Phase 2), and stores photos (`Storage`) |

### 2.3 Launch Success Criteria (How We Verify MVP Works)
1. Every arrow in `02`'s four order diagrams passes automated tests, and no invalid combination of Order, Payment, and Delivery status is ever possible.
2. Atomic stock reservation (locking rows during seller acceptance) prevents overselling numerical stock when two orders arrive at the same second.
3. All **13 entries in the Timer & Monitor Register (8 automatic deadline timers + 5 periodic 60-second flag monitors)** work reliably on the server even if users close their phones.
4. Platform fee stays **`0%` at launch**, while keeping configurable fee fields in the order record for future use.

---

## 3. All Approved Business Rules (Plain-English Summary)

- **City, Categories & Future Voice Scope:** Launching in Faisalabad first, vegetables first, built cleanly so new cities and categories (like fruits or groceries) can be turned on later. **Urdu Voice Shopping** (letting users speak orders in Urdu) is strictly **after launch**; there are **no platform-employed delivery riders** at launch.
- **Apps & Login:** One unified Flutter mobile app containing role-gated **Customer Mode** and **Seller Mode** sharing one Email/Password login (`Supabase Auth` — no paid SMS OTP), with automatic login persistence, remembered email, and in-app mode switching (independently guarded by backend RBAC). Admins use a React web dashboard.
- **Location & Shop Ranking:** Hybrid GPS + manual Faisalabad area picker. Sellers pick Faisalabad service areas, optional max delivery distance (km), and optional minimum order value (`min_order_amount_pkr`, can be left empty). Pickup lists active Faisalabad shops sorted nearest-first (`10 km` default stored in settings, with a toggle for all Faisalabad). Shops rank in **2 groups**: **Open Now** first (sorted by nearest distance at MVP; `40% Distance + 35% Rating + 25% Reliability` composite is **FYP Stretch** — weights adjustable only by Super-Admin; exact math formulas live in `04_TECHNICAL_ARCHITECTURE.md`), and **Closed / Vacation** grayed out at the bottom.
- **Catalogue & Stock:** Preloaded common vegetable library + seller custom/uncommon items; sellers pick their own shop categories and standard units (`kg`, `500g`, `250g`, `100g`, `dozen`, `piece`, `bundle`) or custom units. Cross-seller price comparison works only on standard-unit items linked to the Global Library. Name, price (> 0), unit, and category are mandatory; duplicate warnings don't block publishing; deleting hides items safely (`soft-delete`) without hurting old receipts. Operational Admin approves single global items/updates; Super-Admin handles bulk global edits; global edits never overwrite seller prices, photos, or custom titles. Dual stock per item: **Numerical Stock** (subtracted on Seller Accept, restored automatically on pre-handover cancel) or **Available/Unavailable toggle**.
- **Cart, Scheduling & Checkout:** 1 seller per cart (asks confirmation before clearing for another seller); guest cart transfers automatically after login at Checkout; out-of-area addresses disable only Delivery while keeping the cart for Pickup; **Immediate** or **Scheduled** (`Today + Tomorrow` only, 1-hour slots, closes `60 min` before slot starts); **mandatory contact phone number** (no OTP) + **fixed ordered quantities at MVP** (`quantity * unit_price`); 3 substitution choices (*Ask me first*, *Remove unavailable item & deliver rest* [no wait, cancels if 0 items left], *Cancel entire order*); pre-prep edits allowed while `ACCEPTED` (10-min seller approval).
- **Orders, Timers & Handover:** Separate `Order`, `Payment`, and `Delivery` statuses; `15-min` seller accept timer (starts at next opening time for overnight scheduled orders); quick ETA preset buttons (`30/45/60 min`) on immediate delivery accept; free customer cancel before packing; 1x prep/packed-pickup cancel (`5m` seller → `15m` admin → auto-cancel at `20m` total, returning to `PREPARING` or `READY_FOR_PICKUP` if denied); `5m` dispatch stop-delivery request; `10m` unavailable-item customer approval; `15m` missed-slot grace (max 2 flags total: 1 initial + 1 re-flag) + free cancel; single-screen Handover + *"Cash Received / Not Received"* step; early customer confirmation marks `COMPLETED` while keeping the `2-hour` issue window open (verified reviews unlock at `COMPLETED` unless a complaint is open); pickup no-show allowed at `2 hours after Ready OR shop closing time` (whichever comes first; no Pickup PIN at MVP, empty `pickup_code` column kept for later); 3 verified customer-caused failed handovers in 30 days → manual Admin review (never auto-ban); **Call buttons visible only while order is active (until the 2-hour issue window closes with no open complaint)**.
- **Admin Rules & Account Deletion:** Operational Admin handles seller verification, moderating listings/reviews, single global item approvals/updates, prep-cancel escalations, COD/complaint verdicts, warnings, temporary restrictions (up to 14 days), and temporary seller holds. Super-Admin only handles indefinite suspensions, permanent bans, bulk global edits, ranking weights, creating/removing Operational Admins, commission rates, and new cities. Account deletion is blocked while active orders or open disputes exist; once clear, login turns off and private details (`PII`) are scrubbed while keeping anonymized order/cash ledgers.

---

## 4. What We Build Now (MVP) vs. Later (Post-Launch)

| Feature Group | **IN MVP (Build Now)** | **POST-LAUNCH (Phase 2+)** | **OUT OF LAUNCH SCOPE** |
|---|---|---|---|
| **Customer Experience** | Guest browsing, GPS/manual Faisalabad area, English/Urdu UI & search, standard-unit price comparison, 1-seller cart, checkout login + cart merge, mandatory phone + active-order Call button, fixed quantities, Delivery/Pickup, Today/Tomorrow 1h slots, 3 unavailable-item choices, live 3-part tracking, pre-prep edits, cancellations, 2h issue window, complaints + photo proof, COD cash disputes, verified reviews (locked while a complaint is open), account security/deletion, switch to Seller Mode | **Urdu Voice Shopping** *(speaking Urdu orders to build a suggested cart)*, post-packing exact-weight billing adjustments, saved favorite baskets / 1-tap reorder | Multi-seller single checkout cart, online card or wallet payments |
| **Seller Experience** | Email/password login + Seller Mode switch, Basic & Additional verification photos, draft shop setup while pending, 4 availability controls, Faisalabad areas + radius + optional min order value + delivery fees, preloaded vegetable import + custom items, duplicate warnings, soft-delete, global item suggestions + version notices, numerical/toggle stock, 15m accept (+ ETA quick buttons & 1-tap Remove & accept), prep/unavailable/cancel/interception actions, active-order Call customer button, single-screen handover + cash confirm, failed handover proof | Bulk CSV spreadsheet price/stock editor, weight-adjusted billing, advanced shop sales analytics | Third-party courier company integrations |
| **Admin Experience** | React Web Dashboard, Super-Admin vs. Operational Admin roles, seller verification queue, Operational single global approvals/updates + Super-Admin bulk edits, post-publish listing/review moderation, 15m prep-cancel escalation queue, COD & complaint verdicts, 3-failed-handover manual review, delayed/overdue filter tabs, ranking weights (`40/35/25`) & city/commission settings | Automated fraud/anomaly pattern dashboard | Real-time platform rider dispatch console |
| **Backend Foundation** | Separate `Order/Payment/Delivery` statuses, server-side timer engine, atomic stock locking, `0%` configurable commission fields, optional empty `pickup_code` column, city/category-ready database, authenticated live seller listing endpoint for future voice assistant | Separated Urdu speech-to-cart AI service | Platform-owned Rider App |

---

## 5. Detailed MVP Modules & Test Scenarios

### Module 1: Login, Linked Accounts & Account Controls
- **Rules:**
  - Email/Password login via `Supabase Auth` across Customer App, Seller App, and Admin Web Dashboard (no paid SMS OTP).
  - Persistent login sessions + remembered email saved securely on the phone (`SecureStorage`).
  - Guests browse freely with zero login; tapping Checkout requires login and merges the guest cart automatically.
  - One `Supabase Auth` login links both a Customer profile and a Seller shop profile inside the unified Flutter app.
  - Account deletion is blocked if active orders or open cash/order disputes exist; once settled, login is disabled and personal info (`PII`) is anonymized while keeping anonymized order/cash records.
- **Test Scenarios (Acceptance Criteria):**
  - *AC-1.1:* **Given** a logged-out guest has 3 items in their cart, **When** they tap Checkout and log in, **Then** they go straight to Checkout with all 3 items preserved.
  - *AC-1.2:* **Given** a Customer email already exists, **When** that person logs into the Seller App with the same email/password, **Then** they can activate a Seller shop profile on the same account without creating a duplicate login.
  - *AC-1.3:* **Given** a user has an order in `PREPARING` or an open cash dispute, **When** they request account deletion, **Then** the server blocks deletion and lists the blocking order/dispute IDs.

### Module 2: Location, Shop Ranking & English/Urdu Search
- **Rules:**
  - Customer sets location by GPS auto-detect (snapped to Faisalabad neighborhood) or manual area/pin selection.
  - **Delivery tab:** Shows verified sellers whose selected areas + optional max km radius cover the customer's location.
  - **Pickup tab:** Shows verified Faisalabad sellers sorted nearest-first (default `10 km` setting, with toggle to show all Faisalabad).
  - **2-Tier Ranking:** Open/Available shops always appear first (`40% Distance + 35% Rating + 25% Reliability`); Closed/Outside-Hours/Vacation shops appear grayed out at the bottom. *(Exact math formulas live in `04_TECHNICAL_ARCHITECTURE.md`.)*
  - Full English & Urdu UI toggle (with automatic Right-to-Left layout in Urdu) and bilingual search.
- **Test Scenarios:**
  - *AC-2.1:* **Given** Seller A is open (2 km away) and Seller B is in Vacation Mode (0.5 km away), **When** customer views nearby shops, **Then** Seller A appears above Seller B, and Seller B shows grayed out with a "Vacation Mode" badge.
  - *AC-2.2:* **Given** customer switches app language to Urdu, **When** browsing shops and checkout, **Then** text renders in Urdu with Right-to-Left (`RTL`) alignment.

### Module 3: Hybrid Product Library, Version Sync & Dual Stock
- **Rules:**
  - Clean separation of 4 things: **Global Product Library**, **Seller Listings** (optional link to Global), **Shop Categories & Units**, and **Order Item Snapshots** (frozen receipt copies).
  - Preloaded common vegetables allow 1-tap import; sellers can also publish custom/uncommon items directly.
  - Mandatory fields before publish: `name`, `price > 0` (PKR), `unit`, and `category`. Non-blocking duplicate warnings alert on similar names.
  - Standard selectable units (`kg`, `500g`, `250g`, `100g`, `dozen`, `piece`, `bundle`) + optional custom unit text. Cross-seller price comparison normalizes unit prices **only** on standard-unit listings linked to the same Global Product.
  - Sellers can suggest custom items to the Global Library. Operational Admin approves/publishes single global updates; Super-Admin handles bulk structural updates. Global updates never overwrite a seller's custom name, photo, price, unit, or stock—sellers see a version notice instead.
  - Soft-delete hides a listing from storefronts while keeping historical order receipts intact.
  - Dual stock per item: **Numerical Stock** (subtracted atomically on Seller Accept, auto-unavailable at `0`, auto-restored on pre-handover cancel) or **Available/Unavailable toggle**.
- **Test Scenarios:**
  - *AC-3.1:* **Given** Seller A has `5 kg` numerical stock of Tomatoes, **When** Seller A accepts a `3 kg` order and tries to accept another `3 kg` order simultaneously, **Then** the first succeeds (`2 kg` left) and the second fails cleanly without overselling.
  - *AC-3.2:* **Given** Seller A customized Global Tomato's name and photo, **When** Admin publishes Global Tomato v2, **Then** Seller A's title, price, photo, and stock stay untouched and Seller A sees a non-destructive "v2 available" notice.
  - *AC-3.3:* **Given** Seller A deletes a listing that was sold before, **When** anyone opens past orders, **Then** original item name, unit, and price snapshot stay intact.

### Module 4: Seller Verification, Availability & Service Areas
- **Rules:**
  - Basic Verification requires: Shop Name, Seller Full Name, Contact Phone, Faisalabad Shop Address/Pin, and 1 proof photo (`CNIC front` or `shopfront photo`) saved privately.
  - While `PENDING_VERIFICATION`, sellers can build draft catalogues, hours, and delivery areas in-app, staying hidden from customers until approved.
  - Operational Admin can approve (`VERIFIED_ACTIVE`), reject, request **Additional Verification** (full CNIC, utility bill, call), or apply a temporary hold.
  - Seller manages 4 availability controls: Manual Open/Closed toggle, Weekly Opening Hours, Temporary Closure, and Vacation Mode.
  - Seller configures Faisalabad service areas, optional max distance (km), **optional minimum order value (`min_order_amount_pkr`, can be empty)**, Pickup on/off, and Delivery fee (`PKR >= 0`).
- **Test Scenarios:**
  - *AC-4.1:* **Given** a seller is `PENDING_VERIFICATION`, **When** they add 10 items and pick service areas, **Then** items save in draft mode and stay hidden from customers until Admin approves the shop.

### Module 5: Cart, Checkout, Scheduling & Unavailable-Item Choices
- **Rules:**
  - One seller per cart; adding from another seller asks confirmation before clearing the cart.
  - If the delivery address is outside a seller's areas/radius, only Delivery is disabled (*"Outside seller delivery area — Pickup available"*) while keeping the cart intact.
  - Order timing: **Immediate** (while open) or **Scheduled** (`Today + Tomorrow`, `1-hour` slots aligned to shop hours, closing `60 min` before slot start).
  - Unavailable-item preference at checkout: `Ask me first` (default), `Remove unavailable item & deliver the rest`, or `Cancel entire order if any item is unavailable`.
  - **Mandatory Contact Phone & Fixed Quantities:** Customer provides a valid contact phone number at checkout (no SMS OTP), and totals use **fixed ordered quantities at MVP** (`ordered_qty * unit_price`).
  - If seller configured `min_order_amount_pkr`, checkout blocks orders below that subtotal with a clear message.
  - Checkout displays `Items Subtotal + Seller Delivery Fee + PKR 0 Platform Fee = Total COD Due`.
- **Test Scenarios:**
  - *AC-5.1:* **Given** time is `14:05` and shop hours are `09:00–21:00`, **When** customer checks Today's scheduled slots, **Then** `15:00–16:00` is closed (inside 60-min cutoff) and `16:00–17:00` onward are open.
  - *AC-5.2:* **Given** cart has Seller A items and customer taps Add on Seller B, **When** customer cancels the confirmation popup, **Then** Seller A's cart remains unchanged.
  - *AC-5.3:* **Given** Seller A sets `min_order_amount_pkr = 300`, **When** customer tries to check out a `PKR 220` cart, **Then** checkout blocks submission and shows the `PKR 300` minimum.
  - *AC-5.4:* **Given** customer has no saved phone number, **When** placing an order at checkout, **Then** checkout requires a phone number (no OTP) and exposes one-tap **Call** buttons between Customer and Seller while the order is active.

### Module 6: Order Lifecycle, Timers, Edits & Cancellations
- **Rules (Matching `02`'s Diagrams & 13-Entry Timer Register):**
  - Strictly separate `Order Status` (16 states), `Payment Status` (7 states), `Delivery Status` (7 states), and `Cancellation Reason Code`, enforcing `02`'s Allowed Combinations Table.
  - **13-Entry Timer & Monitor Register:** **8 automatic state-changing timers** + **5 flag-only monitors checked every 60 seconds**.
  - **Active-Order Call Access:** Both Customer and Seller order screens show a **Call** button using the other person's phone number **until the 2-hour issue window closes with no open complaint**; hidden once closed.
  - **Seller Acceptance (`15 min`):** Deadline starts at `PLACED` (or next shop open time for after-hours scheduled orders). For immediate delivery, seller taps a quick ETA preset (`30 / 45 / 60 min` or custom). Accepting reserves numerical stock atomically.
  - **Pre-Prep Modification (`10 min`):** Customer can request edits while `ACCEPTED`; seller has 10 min to approve/reject (reject or timeout keeps original order intact).
  - **Unavailable Items (`PLACED`, `ACCEPTED`, or `PREPARING`):**
    - *Ask me first:* Moves to `AWAITING_CUSTOMER_ITEM_APPROVAL` (saving `origin_state`, stopping the 15-min accept timer if from `PLACED`), starts `10-min` customer timer; approving returns to `ACCEPTED` (reserving stock if `PLACED`) or `PREPARING`; rejecting/timing out cancels full order.
    - *Remove & deliver rest:* Updates total immediately with no wait. On **`PLACED`**, Seller taps **"Remove item and accept"** (moves straight to `ACCEPTED`, reserves stock on remaining items, stops accept timer). On `ACCEPTED`/`PREPARING`, stays in current state. If 0 items remain, cancels (`SEL_OUT_OF_STOCK`).
    - *Cancel entire order:* Immediate `CANCELLED`.
  - **Cancellations:**
    - Pre-prep (`PLACED`, `ACCEPTED`, `MODIFICATION_REQUESTED`, `AWAITING_CUSTOMER_ITEM_APPROVAL`): Immediate free customer cancel.
    - Seller Emergency Cancel: Allowed in `ACCEPTED`/`PREPARING` with mandatory seller reason code, stock restore, and reliability log.
    - Prep / Packed Pickup (`PREPARING` or `READY_FOR_PICKUP`): `1x` per order → `PREP_CANCEL_REQUESTED` (stores `cancel_origin`) → `5 min` seller → `ADMIN_ESCALATED` (`15 min` admin SLA, auto-cancels at `20 min` total). If Admin denies, order returns to exact `cancel_origin` (`PREPARING` or `READY_FOR_PICKUP`) and **notifies both Customer and Seller** (ready/handover actions and pickup no-show monitor pause during escalation).
    - Dispatch Interception (`OUT_FOR_DELIVERY`): `DISPATCH_INTERCEPT_REQUESTED` (`5 min` seller confirm); reject/expire/delivered continues delivery or completes handover.
  - **Missed Slot (`15 min` grace):** `15 min` past promised ETA/slot end flags `MISSED_SLOT_REVISED_ETA` (**max 2 flags total: 1 initial + 1 re-flag**), requires a Revised ETA, and unlocks free customer cancel.
  - **Handover & 2-Hour Window:** Marking delivered/handed over starts the `2-hour` window (`DELIVERED_PENDING_CONFIRM`). Early customer confirmation sets `COMPLETED` right away while keeping the rest of the `2-hour` issue window open. Auto-completes at `2h` end. Pickup no-show allowed at `2h post-ready OR shop close` (whichever is first; no Pickup PIN in MVP).
- **Test Scenarios:**
  - *AC-6.1:* **Given** an order is `PREPARING` and customer requests cancel, **When** seller ignores 5 min and Admin ignores 15 min, **Then** order auto-cancels at `T+20m` (`CUS_PREP_CANCEL_TIMEOUT`) and restores reserved stock.
  - *AC-6.2:* **Given** seller marks delivered at `14:00` and customer confirms early at `14:10`, **Then** Order Status becomes `COMPLETED` at `14:10` while complaints/COD disputes remain open until `16:00`.
  - *AC-6.3:* **Given** a pickup order is `READY_FOR_PICKUP` and customer requests cancel, **When** seller rejects and Admin denies cancellation, **Then** order returns to `READY_FOR_PICKUP` (not `PREPARING`) and both Customer and Seller are notified.

### Module 7: COD Cash Checks, Complaints, Reviews & Enforcement
- **Rules:**
  - Single-screen Handover + Cash prompt updates Delivery (`HANDED_OVER`) and Payment (`COD_COLLECTED` or `DISCREPANCY_REPORTED`) together.
  - Customers can report a COD cash mismatch or order complaint with photo/text proof inside the `2-hour` issue window.
  - Operational Admin records non-escrow dispute verdicts (Dismiss, Warning/Reliability Penalty + agreed refund/replacement, Temporary Hold) and closes COD discrepancies (`RESOLVED_ADJUSTED` / `RESOLVED_CONFIRMED`).
  - **Verified Reviews unlock at `COMPLETED` and stay locked while a complaint is open (`complaint_open = true`)**, unlocking once the complaint is resolved.
  - **3 Admin-verified customer-caused `FAILED_HANDOVER` events in rolling 30 days** flag the customer for manual Operational Admin review (Dismiss, Warning, up to 14-day COD/order restriction, or escalate to Super-Admin)—never auto-ban.
- **Test Scenarios:**
  - *AC-7.1:* **Given** a customer has 2 verified failed handovers in 20 days and gets a 3rd today, **Then** the account enters the Admin Review Queue and stays active until an Admin manually decides.
  - *AC-7.2:* **Given** an order is `COMPLETED` with an open complaint, **When** the customer tries to post a review, **Then** review submission stays locked until an Admin resolves the complaint.

### Module 8: Notifications, Admin Permissions & Future Hooks
- **Rules:**
  - Push + In-app bilingual (EN/UR) notifications only at launch.
  - Operational Admin vs. Super-Admin permissions enforced strictly on the server and Admin website.
  - Super-Admin only controls: indefinite suspensions, permanent bans, ranking weights (`40/35/25`), creating/removing Operational Admins, commission rates (`0%` launch), and activating new cities/global categories.
  - Admin filter tabs for delayed orders (`Accepted > 30m`, `Preparing > 60m`, `Dispatched > 3h`, `Pickup Ready > 2h`) and `Open Discrepancies > 24h`.

---

## 6. Non-Functional Requirements (Quality, Speed & Safety Rules)

| Requirement | Plain-English Standard |
|---|---|
| **Password & API Security** | Passwords managed only by `Supabase Auth` (zero plaintext storage); encrypted HTTPS traffic; login pass (`JWT`) and role checked on every protected server endpoint. |
| **Private Photos & Activity Log** | Private `Supabase Storage` folders + 5-minute expiring links (`signed URLs`) for seller IDs and complaint photos; account login/security log available. |
| **Data Integrity** | Permanent frozen item snapshots on orders + `soft-delete` for shop items; one history log row saved for every order state change. |
| **No Overselling (Concurrency)** | Database row-locking (`SELECT FOR UPDATE`) on numerical stock when seller accepts an order so simultaneous orders never oversell. |
| **Reliable Timers** | All **13 timer/monitor entries** run on the backend server in PostgreSQL so app closure or server restarts never drop a deadline. |
| **English & Urdu (`RTL`)** | Full English and Urdu interface switching with Right-to-Left layout and bilingual search across the unified Flutter app and notifications. |
| **Smooth Auth UX** | Stay logged in safely, remember last email, and merge guest cart automatically at Checkout with zero item loss. |
| **Mobile Speed (Faisalabad 3G/4G)** | Small paginated payloads (exact speed targets defined in `04_TECHNICAL_ARCHITECTURE.md`). |
| **Future-Ready Design** | Database & endpoints keep city IDs, `0%` commission fields, empty `pickup_code`, and separate Delivery state ready for future riders and monetization. |
| **Clean Separation** | Unified Flutter App (Customer/Seller UI modules), React Admin Website, FastAPI Backend, and future Voice Assistant separated cleanly behind versioned REST contracts. |

---

## 7. Build Plan & Schedule Safety Cut-Line

### 7.1 Four Build Milestones
1. **Milestone 1 — Database & FastAPI Backend:** Supabase PostgreSQL tables (Haversine FYP discovery), Auth/RBAC security checks, timer/outbox worker, and core API endpoints.
2. **Milestone 2 — React Admin Web Dashboard:** Operational Admin & Super-Admin login, seller verification queue, global library approvals/versioning, escalation/dispute queues, delayed tabs, and platform settings.
3. **Milestone 3 — Unified Flutter App (Seller Mode):** Onboarding & draft setup, availability/areas/fees, hybrid catalogue + dual stock, and order fulfilment + single-screen handover/cash check.
4. **Milestone 4 — Unified Flutter App (Customer Mode) & End-to-End Testing:** Guest discovery + EN/UR RTL, price comparison, 1-seller cart, checkout login merge & slots, live tracking, 2h complaints/COD disputes, verified reviews, in-app role mode switch, and full automated tests.

### 7.2 Pre-Agreed FYP Cut-Line Order (If Time Runs Short)
The core flow (**guest browse → checkout login & cart merge → seller accept + stock lock → handover + cash → verified review**) is **never cut**. If deadline pressure hits, trim strictly in this order:
1. **Scheduled orders** (keep Immediate orders only)
2. **Pre-prep order edits** (keep free pre-prep cancellation)
3. **In-app quick mode-switch drawer shortcut** (rely on explicit sign-in role tab)
4. **Packed-pickup cancellation (`READY_FOR_PICKUP`)** (leave pickup ending by handover or no-show)
5. **Urdu RTL layout polish** (keep bilingual English/Urdu text strings)

---

## 8. Approval Status & Next Step

- **Approval Status:** `APPROVED` — Plain-English Readability Pass applied and synced with locked `04_TECHNICAL_ARCHITECTURE.md` v2.8.
- **Next Step:** Review **`05_DATABASE_ERD.md`** → **`06_API_SPECIFICATIONS.md`** → Start Coding!
- **File Location:** `docs/03_PRD_AND_MVP.md`

---

## 9. Optional FYP Traceability Appendix (For University Report / Cross-Check Only)

*(You do **not** need to read this table to understand the app—it simply maps each module above to the IDs used in `01_MASTER_PRODUCT_RULEBOOK.md` for FYP grading.)*

| PRD Section | Mapped Rulebook & Decision IDs |
|---|---|
| **Module 1 (Auth & Account)** | `FR-CUS-007`, `FR-CUS-018`, `FR-CUS-019`, `FR-SEL-001`, `FR-SEL-019`, `FR-ADM-001`, `D-04`, `D-27`, `D-29`, `JRN-01`, `JRN-03`, `PBD-01`, `NFR-001`, `NFR-007` |
| **Module 2 (Location & Ranking)** | `FR-CUS-001`–`FR-CUS-005`, `D-02`, `D-11`, `D-28`, `D-30`, `PBD-02`, `PBD-03`, `NFR-006`, `NFR-008` |
| **Module 3 (Catalogue & Stock)** | `FR-CUS-005`, `FR-SEL-005`–`FR-SEL-011`, `FR-ADM-003`–`FR-ADM-004`, `FR-SYS-001`, `D-05`, `D-06`, `D-08`, `D-09`, `D-22`, `D-23`, `PBD-04`, `PBD-05`, `NFR-003`, `NFR-004` |
| **Module 4 (Seller Setup & Areas)** | `FR-SEL-002`–`FR-SEL-004`, `FR-ADM-002`, `D-10`, `D-12`, `D-16`, `D-21`, `JRN-02`, `PBD-17`, `PBD-18` |
| **Module 5 (Cart & Checkout)** | `FR-CUS-006`, `FR-CUS-008`, `FR-CUS-009`, `D-03`, `D-07`, `D-14`, `D-15`, `D-17`, `D-19`, `JRN-04`, `PBD-06`, `PBD-15` |
| **Module 6 (Lifecycle & Timers)** | `FR-CUS-010`–`FR-CUS-015`, `FR-SEL-012`–`FR-SEL-016`, `FR-ADM-005`, `FR-SYS-002`–`FR-SYS-003`, `D-13`, `D-20`, `OP-01`–`OP-08`, `PBD-07`–`PBD-12`, `PBD-14`, `PBD-16`, `NFR-005` |
| **Module 7 (COD, Complaints & Reviews)** | `FR-CUS-016`, `FR-SEL-017`–`FR-SEL-018`, `FR-ADM-006`–`FR-ADM-007`, `FR-SYS-004`–`FR-SYS-005`, `D-14`, `D-18`, `D-26`, `OP-09`, `PBD-13`, `PBD-17`, `NFR-002` |
| **Module 8 (Notifications & Admin)** | `FR-CUS-017`, `FR-CUS-020`, `FR-SEL-019`, `FR-ADM-008`–`FR-ADM-009`, `FR-SYS-006`, `D-01`, `D-15`, `D-24`, `D-25`, `D-30`, `ECO`, `NFR-009`, `NFR-010` |
