# 00_EXECUTIVE_BRIEF.md — Sabzi Wala Project Brief & Supervisor Handout

**Read Time:** ~4 Minutes (Designed to be understood completely on its own—even by a non-technical reader—before looking at the detailed files or diagrams.)  
**Project Status:** Architecture & Schema Design Complete (`02`, `03` v1.2, `04` v2.9 Sec 4.6, `05` v1.6 `APPROVED`; `06` v1.4 `PROPOSED` with critical Sec 3.1 & 11.1 technically accepted — ready for formal sign-off & implementation)

---

## 1. What Is Sabzi Wala? (In 30 Seconds)

**Sabzi Wala** is a mobile marketplace that connects households in **Faisalabad** with local neighborhood vegetable sellers (**vegetables first**, with freedom for shops to list everyday side items too).

- **How Customers Buy:** Browse nearby shops for free without logging in, pick **Home Delivery** (managed by the shop) or **Shop Pickup**, and pay **Cash on Delivery (COD)**.
- **Cost to Sellers at Launch:** **0% commission** (free to sell at launch, with settings ready if fees are introduced later).
- **Languages:** Full **English and Urdu** (including right-to-left Urdu screen layout).

---

## 2. The Applications & Who Uses Them

| Application | Who Uses It | Main Purpose |
|---|---|---|
| **1. Sabzi Wala Mobile App** *(Single Unified Flutter App — Android/iOS; Customer Mode + Role-Gated Seller Mode)* | **Guests, Registered Customers & Local Shopkeepers** | **Customer Mode:** Pick Faisalabad area (GPS or manual), compare vegetable prices across nearby shops, fill a 1-seller cart, place immediate or scheduled COD orders, track progress, report issues, and leave verified reviews.<br/>**Seller Mode (Role-Gated):** Submit ID/shopfront verification, import common vegetables or add custom items, set delivery areas & fees, manage stock (exact kg/pieces or simple Available toggle), accept/pack orders, and confirm cash received. |
| **2. Admin Web Dashboard** *(React Website)* | **Operational Admins & Super-Admin** | Verify new shops, moderate listings/reviews, resolve escalated cancellations & COD cash disputes, monitor delayed orders, and configure city/ranking rules. |

> **One Login & In-App Mode Switching:** The unified mobile app uses Email + Password (`Supabase Auth`, avoiding paid SMS OTP costs at launch). A shopkeeper who also buys as a customer uses the same account and switches between Customer Mode and Seller Mode in the app drawer (with server-side role checks enforcing permissions).

---

## 3. How a Normal Order Works (6 Simple Steps)

1. **Browse & Pick:** A customer opens the app (no login needed), chooses their Faisalabad area, sees **Open Shops first** (ranked by nearest distance at MVP; `40% Distance + 35% Rating + 25% Reliability` composite is **FYP Stretch**) and **Closed Shops grayed out at the bottom**, and adds vegetables from **one shop** into their cart.
2. **Checkout & Order Timing:** Tapping Checkout prompts login (automatically keeping their cart), asks for a contact phone number, lets them pick **Immediate** or **Scheduled** (Today or Tomorrow in 1-hour slots, closing 60 min before the slot), and asks what to do if an item runs out (*Ask me first*, *Remove & send rest*, or *Cancel whole order*).
3. **Seller Accepts (15-Minute Rule):** The shopkeeper gets a phone alert and has **15 minutes** to accept (for overnight scheduled orders, the 15 minutes start when the shop opens). The moment they accept, stock is safely locked so another customer cannot buy the same last kilos.
4. **Packing & Delivery/Pickup:** The seller marks **Preparing**, then either **Ready for Pickup** or **Out for Delivery** (choosing a quick delivery ETA like `30 / 45 / 60 min`).
5. **Handover & Cash Check:** At the door or shop counter, the seller taps **Delivered / Handed Over** and answers one prompt: *"Did you collect PKR [total] cash?"* (`Yes` or `No`).
6. **2-Hour Safety Window & Review:** The customer gets **2 hours** after handover to report spoiled items, short weight, or a cash mismatch (with photo proof). Tapping *"Confirm Order Received"* early marks the order **Completed** right away while keeping the rest of that 2-hour safety window open. Once completed (and no complaint is open), the customer can post a **verified star review**.

---

## 4. How Real-World Problems Are Handled (Built-In Safeguards)

- **Two People Buy the Last 2 kg at the Same Second:** The database locks the product row during Seller Acceptance so only the first acceptance succeeds—zero overselling.
- **Item Runs Out While Packing:** If *"Ask me first"* was chosen, the customer gets **10 minutes** to approve the change before auto-cancel. If *"Remove & deliver rest"* was chosen on a new order, the seller taps one **"Remove item and accept"** button.
- **Customer Wants to Cancel:**
  - *Before packing starts:* **Instant free cancel** (locked stock goes right back into inventory).
  - *While packing (or packed for pickup):* Allowed **once per order**. Seller gets **5 minutes** to agree; if they refuse or stay silent, it escalates to an Admin (**15-minute deadline**, auto-cancels at **20 minutes total**).
  - *Right when dispatched:* Seller gets **5 minutes** to confirm if they could stop the rider/delivery.
- **Late Delivery:** If delivery passes its promised time by **15 minutes**, the order flags as delayed, requires a new ETA from the seller, and unlocks a **free cancel** button for the customer.
- **Fake Accounts / Doorstep Refusals:** Customers are capped at **3 unanswered new orders** at once. If a customer causes **3 Admin-verified failed handovers within 30 days**, Admin manually reviews the account (warning, up to 14-day order block, or Super-Admin ban)—never an automatic blind ban.
- **Phone Privacy:** Customer and Seller can call each other **only while the order is active**—once the 2-hour post-handover window closes with no open complaint, phone numbers hide automatically.

---

## 5. What We Build Now (MVP) vs. Later

| **Building Now (MVP — Launch)** | **After Launch (Phase 2)** | **Out of Scope at Launch** |
|---|---|---|
| Single Unified Flutter App (Customer + Seller Modes) + React Admin Web | **Urdu Voice Shopping** (speak Urdu orders into a suggested cart) | Platform-employed rider fleet |
| Faisalabad areas + GPS + Delivery & Pickup (`10 km` default) | Post-packing exact-weight billing changes | Online card / Easypaisa / JazzCash payments |
| Preloaded vegetable library + custom seller items + dual stock | Saved favorite baskets & bulk CSV price uploads | Multi-seller single checkout cart |
| Full 16-state order engine, 13 server timers/monitors & COD cash disputes | Multi-city expansion & configurable commission % | Third-party courier APIs |

---

## 6. Guide to the Complete Document & Diagram Pack (5 Detailed Specs + This Brief)

If you want to inspect the exact rules, diagrams, database schema, or API contracts behind this summary, **5 detailed specifications** exist in `docs/` *(older early discovery notes are kept separately in `docs/_archive/` for historical traceability only and are superseded by these active files)*:

1. **`docs/02_USER_JOURNEYS_AND_ORDER_LIFECYCLE.md` (`APPROVED`)** — Step-by-step customer, seller, and admin journeys + **4 Order Diagrams**:
   - *Diagram 1:* Normal Happy-Path Order Flow
   - *Diagram 2:* Out-of-Stock Items & Pre-Prep Order Edits
   - *Diagram 3:* Rejections, Cancellations, Escalations & Stop-Delivery
   - *Diagram 4:* Separate COD Cash Status & Delivery Status
   - *Plus:* Allowed `16 × 7 × 7` State Matrix & 13-Entry Timer/Monitor Register
2. **`docs/03_PRD_AND_MVP.md` (`APPROVED`, `v1.2`)** — Complete feature requirements (`[FYP Mandatory]` vs. `[FYP Stretch]`), acceptance criteria (`AC-*`), 4 build milestones, and schedule cut-line order.
3. **`docs/04_TECHNICAL_ARCHITECTURE.md` (`APPROVED v2.8 Baseline + Erratum v2.9 Sec 4.6 Technically Accepted`)** — **1 System Architecture Diagram** (Unified Flutter app, React Admin Web, Python FastAPI + single worker, Supabase Auth/PostgreSQL [SQL Haversine for FYP → PostGIS in Phase 2]/Storage, and FCM), `sabziwala_api_role` security model, canonical timer/outbox design (`ADR-TIMER-LOCK-01`), hosting plan, and shop ranking math.
4. **`docs/05_DATABASE_ERD.md` (`APPROVED v1.6 — Design Complete, Runtime Integration Tests Pending Migration Execution`)** — Full **37-table PostgreSQL ERD**, constraints, RLS policies, append-only `stock_movements` ledger with hardened `SECURITY DEFINER` reversal trigger, and the **6-part `sabziwala_api_role` integration test plan** awaiting live PostgreSQL execution.
5. **`docs/06_API_SPECIFICATIONS.md` (`PROPOSED v1.4 — Reviewed Sec 3.1 & 11.1 Technically Accepted`)** — Complete REST API & background worker contracts (`/api/v1/*`), checkout idempotency parity, COD handover matrix, crash-safe anonymization cleanup, and deadlock-free timer execution (`Tx 0 / Tx 1 / Tx 2 / 23505`).

> **Current Stage & Immediate Next Action:** All design documents are complete and aligned (`06` v1.4 awaiting formal sign-off). **Next:** Provision PostgreSQL/Supabase → run the `05` v1.6 migrations & **6 `sabziwala_api_role` integration tests** → build the `[FYP Mandatory]` FastAPI backend, React Admin Web Dashboard, and Unified Flutter App!
