# 02_USER_JOURNEYS_AND_ORDER_LIFECYCLE.md — Sabzi Wala User Journeys & Order Lifecycle

**Status:** `APPROVED` (Explicitly approved by Product Owner; formatted with plain-English workflows, 4 focused Mermaid diagrams, bug fixes, and 8 approved MVP defaults)  
**Grounded In (Archived History):** `docs/_archive/01_MASTER_PRODUCT_RULEBOOK.md` and `docs/_archive/01a_PBD_RESOLUTIONS.md`

---

## 1. Purpose

Provide a crystal-clear, plain-English specification of every **User Journey**, **Order/Payment/Delivery State Machine**, and **Exception Workflow** for **Sabzi Wala**.

To keep this document easy to read for product review and FYP defense while preserving full engineering precision:
- Workflow prose and diagrams use **plain everyday English** (no inline code tags like `(OP-03, PBD-08)` inside sentences).
- Exact requirement and decision traceability (`D-*`, `OP-*`, `PBD-*`, `FR-*`) is consolidated in clean **Rule Reference** tables.
- The Order Lifecycle is split into **4 focused mini-diagrams** so each diagram renders cleanly on a single screen and exports easily to PNG/SVG.

---

## 2. Recommended MVP Defaults Applied (For Your Transparency)

Per your approval to adopt practical e-commerce defaults for basic workflow mechanics, the following **8 sensible defaults** have been applied in this document:

1. **Packed Pickup Cancellation (`READY_FOR_PICKUP`):** If a customer requests cancellation after a pickup order is packed, it reuses the same **5-minute seller + 15-minute admin escalation** flow as preparation cancellation (1 attempt max per order) rather than permanently trapping the customer.
2. **Immediate Delivery ETA at Acceptance:** When accepting an **immediate delivery** order, the seller taps a quick promised ETA preset (`30 min`, `45 min`, or `60 min`, or custom minutes) so the 15-minute "missed slot" rule works cleanly for immediate orders too.
3. **Emergency Seller Cancel After Acceptance:** Sellers can cancel an already-accepted order in an emergency by selecting a mandatory reason code (`SEL_*`); this restores reserved stock and records a seller reliability penalty.
4. **1-Tap "Remove Item & Accept" on `PLACED`:** If a seller flags an unavailable item on a new `PLACED` order and the customer's checkout preference is *"Remove unavailable item & deliver the rest"*, the seller uses a 1-tap **"Remove item and accept"** action—removing the item, recalculating the COD total, notifying the customer, stopping the 15-min timer, reserving stock on remaining items, and moving directly to `ACCEPTED` (no accidental auto-accept without seller action).
5. **Single-Screen Handover + Cash Check:** When marking an order delivered/handed over, the seller answers one prompt (*"Did you collect PKR [total] cash?"* → `Yes` / `No`), updating Delivery Status and Payment Status atomically while keeping both statuses separate in the database.
6. **Reviews Locked During Open Complaints:** Once an order is `COMPLETED`, the customer can submit a verified review—unless `complaint_open` is true, in which case the review stays locked until the complaint is resolved by Admin.
7. **Anti-Abuse Limits:** Prep-stage cancellation is limited to **1 request per order**, and missed-slot ETA flags are capped at **max 2 flags total (1 initial missed slot + 1 re-flag)**.
8. **13-Entry Timer & Monitor Register (8 Timers + 5 Periodic Sweep Monitors):** The register tracks **8 state-changing timers** plus **5 flag-only monitors** computed by a single lightweight periodic sweep query that powers Admin filter views (*Accepted > 30m*, *Preparing > 60m*, *Dispatched > 3h*, *Pickup Ready > 2h*, *Open Discrepancies > 24h*) and seller reminders.

---

## 3. Customer User Journeys (Unified Flutter App — Customer Mode)

### CJ-01: Guest Discovery, Location & Single-Seller Cart
1. **Language & Location:** Customer opens the Sabzi Wala Flutter App (Customer Mode, English or Urdu RTL) with **no login required**. They either allow GPS auto-location or manually pick/pin a Faisalabad area.
2. **Ranked Shop List:** Nearby verified sellers appear in two clear tiers:
   - **Open & Available shops first**, sorted by `40% Distance + 35% Rating + 25% Reliability`.
   - **Temporarily closed, outside opening hours, or on vacation shops** shown grayed out at the bottom (customers can still browse prices or schedule ahead).
   - For **Pickup**, customers see active Faisalabad shops sorted by distance (`10 km` default, expandable city-wide).
3. **Search & Price Comparison:** Customer searches in English or Urdu. On items linked to the Global Product Library with standard units (`kg`, `500g`, `250g`, `100g`, `dozen`, `piece`, `bundle`), the app shows normalized cross-seller price comparisons. Custom seller units display as written.
4. **Add to Cart:** Customer browses a shop's categories, live prices, and stock status, and adds items. Out-of-stock items cannot be added.
5. **Switching Sellers (Cart Conflict):** If the cart already contains items from Seller A and the customer tries to add an item from Seller B, a confirmation popup asks: *"Your cart has items from [Seller A]. Clear cart and start a new one with [Seller B]?"* Confirming clears Seller A's cart; cancelling keeps it intact.

### CJ-02: Checkout Login Gate, Scheduling & Placing a COD Order
1. **Checkout Auth Gate:** Tapping **Checkout** while logged out opens Email/Password Login or Sign-Up (with remembered email). Immediately after signing in, the guest cart **merges automatically** into the customer's account and returns straight to Checkout.
2. **Restriction Check:** Backend confirms the customer account has no active COD/order suspension.
3. **Delivery vs. Pickup:**
   - **Delivery:** Customer picks a saved/pinned Faisalabad address. If the address is outside the seller's service areas or optional distance radius, the cart stays intact, **Delivery** is disabled with *"Outside seller delivery area — Pickup available"*, and the customer can switch to Pickup or pick another seller. Valid delivery shows the seller's exact fee (or Free Delivery).
   - **Pickup:** Shows shop pickup address, hours, and `PKR 0` delivery fee.
4. **Immediate vs. Scheduled:**
   - **Immediate:** Available only while the shop is currently open.
   - **Scheduled:** Available for **Today or Tomorrow** in **1-hour slots** aligned to the seller's opening hours, closing **60 minutes before the slot starts**.
5. **If an Item Is Unavailable (Checkout Preference):** Customer selects one:
   - **Ask me first** *(Default — seller's change waits up to 10 minutes for customer approval)*
   - **Remove unavailable item & deliver the rest** *(recalculates COD total and notifies customer with no wait)*
   - **Cancel entire order if any item is unavailable** *(cancels immediately)*
6. **Place Order:** Customer reviews the final total (`Items + Seller Delivery Fee + PKR 0 Platform Fee`) and taps **Place COD Order**. Backend locks in an immutable snapshot of item names, units, and prices, and sets the order to **Placed**.

### CJ-03: Tracking, Modifying & Cancelling an Active Order
1. **Separate Status Tracking:** The Order Detail screen displays three clear statuses: **Order Status**, **Delivery/Pickup Progress**, and **COD Payment Status**.
2. **Before Preparation Starts (Free Edits & Free Cancel):**
   - **Free Cancel:** Customer can cancel anytime before preparation starts (`PLACED`, `ACCEPTED`, `MODIFICATION_REQUESTED`, or `AWAITING_CUSTOMER_ITEM_APPROVAL`) with zero penalty.
   - **Modify Order:** While `ACCEPTED` (before packing starts), customer can request quantity changes, removals, or same-seller additions. The seller has **10 minutes** to approve or decline; if declined or ignored, the original order remains intact.
3. **Unavailable Items During Order:**
   - Under *"Ask me first"*, if the seller marks an item unavailable, the customer gets a push + in-app alert with **10 minutes** to approve the proposed swap/removal or decline. Declining or timing out cancels the full order.
   - Under *"Remove unavailable item"*, the item is removed and the COD total updates automatically (if all items are unavailable, the order cancels cleanly).
4. **Cancelling During Preparation (`PREPARING` or `READY_FOR_PICKUP`):**
   - Allowed **once per order**. Seller gets **5 minutes** to accept. If the seller rejects or doesn't reply in 5 minutes, the request escalates to an Operational Admin with a **15-minute resolution window** (`20 minutes total` from request). If Admin does not resolve in time, the order auto-cancels.
5. **Cancelling Right at Dispatch (`OUT_FOR_DELIVERY`):**
   - Customer requests **Dispatch Interception**. Seller has **5 minutes** to confirm they stopped the delivery. If the seller rejects, ignores for 5 minutes, or marks delivered, the order stays out for delivery (non-cancellable in transit).
6. **Missed Delivery Slot / Late Delivery:**
   - If delivery passes the promised ETA or slot end by **15 minutes**, the customer sees a **Missed Slot** alert with the seller's **Revised ETA** and a free **Cancel Order** button.

### CJ-04: Receiving Order, 2-Hour Issue Window, Verified Review & COD Disputes
1. **Handover & 2-Hour Window:** When the seller marks the order delivered/handed over, a **2-hour issue-reporting clock** starts.
2. **Early Confirmation or Auto-Complete:**
   - Tapping **Confirm Order Received** marks the order `COMPLETED` immediately—**while keeping the rest of that 2-hour window open** to report problems.
   - Taking no action auto-completes the order when the 2 hours end.
3. **Complaints & Cash Discrepancies:** Within the 2-hour window, the customer can file an **Order Complaint** (spoiled/wrong weight/missing items with photo evidence) or report a **COD Cash Discrepancy** (overcharged/wrong change/payment status dispute).
4. **Verified Review:** Once `COMPLETED`, the customer can leave a star rating and text/photo review for the seller—unless `complaint_open` is true, in which case review submission unlocks once the complaint is resolved.

### CJ-05: Account Security, Deletion & In-App Mode Switching
1. **Security Controls:** Customer can change password, view login/activity history, and manage location permissions.
2. **Switch to Seller Mode:** Users with a linked seller profile can tap **Switch to Seller Mode** in the app drawer to jump directly into Seller Mode inside the unified Flutter app (server RBAC remains independently enforced).
3. **Account Deletion:** Blocked if the user has active orders or open COD disputes. Once settled, login is disabled and personal PII (name, email, saved addresses) is anonymized while order/COD audit snapshots remain intact.

| Customer Journey | Rule References |
|---|---|
| `CJ-01` Discovery & Cart | `ECO`, `D-02`, `D-06`, `D-07`, `D-11`, `D-28`, `PBD-02`, `PBD-03`, `PBD-04`, `FR-CUS-001`–`006` |
| `CJ-02` Auth & Checkout | `ECO`, `D-03`, `D-04`, `D-05`, `D-12`, `D-14`, `D-16`, `D-17`, `D-19`, `JRN-01`, `JRN-04`, `PBD-06`, `PBD-15`, `FR-CUS-007`–`010` |
| `CJ-03` Tracking & Changes | `D-17`, `D-20`, `OP-01`–`05`, `OP-07`, `OP-08`, `PBD-05`–`10`, `PBD-12`, `PBD-16`, `FR-CUS-010`–`014` |
| `CJ-04` Handover & Reviews | `ECO`, `D-13`, `D-14`, `D-18`, `D-26`, `OP-06`, `PBD-11`, `PBD-14`, `FR-CUS-015`–`017` |
| `CJ-05` Account & Switching | `D-27`, `D-29`, `JRN-03`, `PBD-01`, `FR-CUS-018`–`019` |

---

## 4. Seller User Journeys (Unified Flutter App — Seller Mode)

### SJ-01: Onboarding, Draft Setup & Verification
1. **Sign In / Link Account:** Seller signs in to the unified Flutter App and opens **Seller Mode** via Email/Password—either creating a new account or using an existing Customer email and tapping **Activate Seller Profile**.
2. **Basic Verification:** Seller submits Shop Name, Full Name, Contact Phone, Faisalabad Shop Pin/Address, and 1 proof photo (`CNIC front` or `shopfront photo`). Status becomes `PENDING_VERIFICATION`.
3. **Draft Shop Setup:** While waiting for Admin approval, the seller can already add products, set hours, and configure delivery areas (kept hidden from customers until approved).
4. **Go Live / Additional Verification:** Once Operational Admin approves, status becomes `VERIFIED_ACTIVE` and the shop appears to customers. If Admin requests additional verification (full CNIC, utility bill, call), the seller uploads documents in-app.

### SJ-02: Hybrid Catalogue, Dual Inventory & Global Library Sync
1. **Add from Preloaded Vegetable Library:** Seller picks common vegetables, customizes shop title/photo/price/unit/category if desired, and chooses either **Numerical Stock** (e.g., `20 kg`) or **Available / Unavailable** toggle.
2. **Create Custom / Uncommon Products:** Seller adds any item not in the preloaded library (required: name, price > 0, unit, category). A **non-blocking duplicate warning** alerts them if a similar item exists. The listing publishes immediately with no approval delay.
3. **Suggest to Global Library & Version Sync:** Seller can submit a custom item for Admin approval into the Global Library. Whenever Admin updates a Global Product, the seller's custom price, title, photo, and stock are **never overwritten**—seller sees a version badge and chooses whether to adopt updated reference info.
4. **Soft Delete:** Deleting a listing hides it from the storefront while preserving historical order records.

### SJ-03: Availability, Service Areas & Delivery Charges
1. **Service Coverage:** Seller picks Faisalabad service areas, sets an optional max delivery distance radius, toggles Pickup on/off, and sets delivery fees (including `PKR 0` free delivery).
2. **Shop Availability Controls:** Seller manages weekly opening hours, a real-time manual Open/Closed toggle, quick Temporary Closure (e.g., restocking), and Vacation Mode (date range).

### SJ-04: Order Acceptance, Packing, Dispatch/Pickup & Cash Collection
1. **15-Minute Acceptance Window:** Seller gets a push + in-app alert for new orders.
   - Immediate/open-hour orders start the **15-minute** timer at placement.
   - After-hours scheduled orders start the **15-minute** timer at the shop's next opening time.
   - Tapping **Accept** atomically reserves numerical stock (for Delivery, seller also picks a quick promised ETA such as `30 / 45 / 60 min`). Rejecting requires a reason; missing 15 minutes auto-expires the order.
2. **Pre-Prep Modifications:** If customer requests an order edit before packing, seller has **10 minutes** to approve or reject.
3. **Packing & Unavailable Items:** Seller taps **Start Preparing**. If an item is missing or spoiled (in `PLACED`, `ACCEPTED`, or `PREPARING`), seller flags it unavailable: under *"Ask me first"* it waits 10 min for customer approval; under *"Remove & deliver rest"* on `PLACED`, seller taps **"Remove item and accept"** (moving straight to `ACCEPTED` with stock reserved and `OP-01` stopped); under *"Cancel entire order"* it cancels immediately.
4. **Cancellations & Interceptions:**
   - **Prep/Ready Cancel Request:** Seller has **5 minutes** to accept; rejecting or staying silent escalates to Admin (15-min window; Admin denial returns to `cancel_origin` and notifies both parties).
   - **Dispatch Interception:** Seller has **5 minutes** to confirm stopping delivery; rejecting or ignoring keeps delivery moving.
   - **Seller Emergency Cancel:** Seller can cancel an accepted/preparing order in an emergency with a mandatory reason code (restores stock; logs reliability penalty).
5. **Dispatch / Pickup Ready & Handover + Cash Confirmation:**
   - **Delivery:** Seller marks **Out for Delivery** (and issues a **Revised ETA** if delayed > 15 min past ETA/slot).
   - **Pickup:** Seller marks **Ready for Pickup**.
   - **Single-Screen Handover + Cash Check:** At handover, seller taps **Mark Delivered / Handed Over** and chooses **"Cash Received"** (`COD_COLLECTED`) or **"Cash Not Received"** (`DISCREPANCY_REPORTED`), starting the customer's 2-hour issue window.
6. **Failed Handover / Pickup No-Show:** If the customer refuses COD, is unreachable, or fails to collect pickup within **2 hours after Ready OR shop closing time** (whichever comes first), seller logs `FAILED_HANDOVER` with reason + note/photo evidence.

| Seller Journey | Rule References |
|---|---|
| `SJ-01` Onboarding | `D-04`, `D-10`, `D-29`, `JRN-02`, `JRN-03`, `PBD-17`, `FR-SEL-001`–`002` |
| `SJ-02` Hybrid Catalogue | `D-05`, `D-06`, `D-08`, `D-22`, `D-23`, `PBD-04`, `FR-SEL-005`–`011` |
| `SJ-03` Areas & Availability | `D-12`, `D-16`, `D-21`, `FR-SEL-003`–`004` |
| `SJ-04` Order Fulfilment | `D-03`, `D-09`, `D-13`, `D-14`, `D-17`, `D-20`, `OP-01`–`09`, `PBD-05`–`16`, `FR-SEL-012`–`018` |

---

## 5. Admin User Journeys (React Web Dashboard)

### AJ-01: Operational Admin Daily Workflows
1. **Seller Verification Queue:** Review basic verification submissions (`CNIC/shopfront photo`); approve to live, reject with feedback, request additional verification, or place a **temporary seller hold pending review**.
2. **Global Product Suggestions & Post-Publish Moderation:** Approve/reject seller-suggested global items; hide or delist violating seller listings or abusive reviews after publication.
3. **Prep-Stage Cancellation Escalations (15-min SLA):** Resolve escalated prep/packed-pickup cancellations by approving cancel (stock restored) or denying cancel (returns to `cancel_origin` — `PREPARING` or `READY_FOR_PICKUP` — and notifies both Customer and Seller; no second request allowed). Unresolved escalations auto-cancel at `T+20 min`.
4. **COD Discrepancies & Order Complaints:** Review customer/seller photo & text evidence; mark COD discrepancy `RESOLVED_ADJUSTED` or `RESOLVED_CONFIRMED`; record non-escrow dispute verdicts (dismiss, seller warning/reliability penalty + agreed refund/replacement, or temporary hold).
5. **3-Failed-Handover Customer Review:** Verify seller-logged `FAILED_HANDOVER` reports. When a customer reaches **3 verified customer-caused failures in a rolling 30 days**, manually issue: Dismiss, Formal Warning, or **Temporary COD/Order Restriction (up to 14 days)**. Escalate severe cases to Super-Admin.
6. **Monitoring Filters:** View lightweight operational filter tabs for delayed orders (*Accepted > 30m*, *Preparing > 60m*, *Dispatched > 3h*, *Pickup Ready > 2h*) and *Open Discrepancies > 24h*.

### AJ-02: Super-Admin Governance Workflows
1. **Permanent Enforcement:** Execute **indefinite seller/customer suspensions** and **permanent bans**.
2. **Admin RBAC:** Create, update, and revoke Operational Admin accounts.
3. **Platform Configuration:** Tune seller ranking weights (`40% Distance / 35% Rating / 25% Reliability`), perform bulk/structural Global Product Library updates, configure future commission/monetization rates (`0%` at launch), and activate new cities/global categories.

| Admin Journey | Rule References |
|---|---|
| `AJ-01` Operational Admin | `D-05`, `D-10`, `D-14`, `D-18`, `D-22`, `D-25`, `D-26`, `OP-03`, `OP-09`, `PBD-13`, `PBD-17`, `PBD-18`, `FR-ADM-001`–`007` |
| `AJ-02` Super-Admin | `D-15`, `D-25`, `D-30`, `PBD-03`, `PBD-18`, `FR-ADM-008`–`009` |

---

## 6. Focused Order, Payment & Delivery Diagrams (4 Clean Mini-Diagrams)

> **Why 4 Diagrams:** Splitting the lifecycle into 4 focused diagrams eliminates spiderweb crossings and lets each diagram export cleanly to PNG/SVG for FYP review.

### Diagram 1: Core Happy-Path Order Lifecycle (Start Here)
```mermaid
stateDiagram-v2
    direction LR
    [*] --> PLACED : Customer places COD order
    PLACED --> ACCEPTED : Seller accepts within 15m (reserve stock)
    ACCEPTED --> PREPARING : Seller starts packing
    PREPARING --> READY_FOR_PICKUP : Pickup packed
    PREPARING --> OUT_FOR_DELIVERY : Delivery dispatched
    READY_FOR_PICKUP --> DELIVERED_PENDING_CONFIRM : Marked handed over (2h window starts)
    OUT_FOR_DELIVERY --> DELIVERED_PENDING_CONFIRM : Marked delivered (2h window starts)
    DELIVERED_PENDING_CONFIRM --> COMPLETED : Customer confirms early or 2h ends
    COMPLETED --> [*]
```

### Diagram 2: Unavailable Items & Pre-Prep Order Changes
```mermaid
stateDiagram-v2
    PLACED --> AWAITING_CUSTOMER_ITEM_APPROVAL : Seller flags item (Ask me first)
    ACCEPTED --> AWAITING_CUSTOMER_ITEM_APPROVAL : Seller flags item (Ask me first)
    PREPARING --> AWAITING_CUSTOMER_ITEM_APPROVAL : Seller flags item (Ask me first)

    state resume_choice <<choice>>
    AWAITING_CUSTOMER_ITEM_APPROVAL --> resume_choice : Customer approves within 10m
    resume_choice --> ACCEPTED : Came from PLACED (reserve stock) or ACCEPTED
    resume_choice --> PREPARING : Came from PREPARING

    AWAITING_CUSTOMER_ITEM_APPROVAL --> CANCELLED : Customer rejects, cancels, 10m expires, or 0 items left

    ACCEPTED --> MODIFICATION_REQUESTED : Customer requests pre-prep edit
    MODIFICATION_REQUESTED --> ACCEPTED : Seller approves, rejects, or 10m expires
    MODIFICATION_REQUESTED --> CANCELLED : Customer free cancel

    CANCELLED --> [*]
```
**Key Rules (Diagram 2):**
- Backend stores `origin_state` (`PLACED`, `ACCEPTED`, or `PREPARING`) whenever entering `AWAITING_CUSTOMER_ITEM_APPROVAL`, and **stops** the 15-minute seller acceptance timer if coming from `PLACED`.
- Item-flagging is blocked while an order is already in `MODIFICATION_REQUESTED`, `PREP_CANCEL_REQUESTED`, `ADMIN_ESCALATED`, `DISPATCH_INTERCEPT_REQUESTED`, or `OUT_FOR_DELIVERY`.
- Under *"Remove unavailable item & deliver rest"*, on `PLACED` the seller's 1-tap **"Remove item and accept"** action removes the item, recalculates COD total, notifies customer, stops `OP-01`, reserves stock, and moves to `ACCEPTED`; in `ACCEPTED`/`PREPARING`, it recalculates and stays in the same state. If 0 items remain, the order moves to `CANCELLED`.
- Under *"Cancel entire order if any item is unavailable"*, flagging an item moves the order directly to `CANCELLED`.

### Diagram 3: Cancellations, Dispatch Interception & Missed Delivery
```mermaid
stateDiagram-v2
    PLACED --> REJECTED : Seller rejects with reason
    PLACED --> EXPIRED_NO_RESPONSE : 15m seller deadline expires
    PLACED --> CANCELLED : Customer free cancel, cancel-all pref, or 0 items left
    ACCEPTED --> CANCELLED : Customer free cancel, seller emergency cancel, cancel-all, or 0 items left
    PREPARING --> CANCELLED : Seller emergency cancel, unavailable cancel-all, or 0 items left

    PREPARING --> PREP_CANCEL_REQUESTED : Customer requests cancel (1x max, cancel_origin = PREPARING)
    READY_FOR_PICKUP --> PREP_CANCEL_REQUESTED : Customer requests cancel (1x max, cancel_origin = READY_FOR_PICKUP)
    PREP_CANCEL_REQUESTED --> CANCELLED : Seller accepts within 5m
    PREP_CANCEL_REQUESTED --> ADMIN_ESCALATED : Seller rejects or 5m silent
    ADMIN_ESCALATED --> CANCELLED : Admin approves or 15m SLA expires
    ADMIN_ESCALATED --> PREPARING : Admin denies, cancel_origin = PREPARING, both notified
    ADMIN_ESCALATED --> READY_FOR_PICKUP : Admin denies, cancel_origin = READY_FOR_PICKUP, both notified

    OUT_FOR_DELIVERY --> DISPATCH_INTERCEPT_REQUESTED : Customer requests stop delivery
    DISPATCH_INTERCEPT_REQUESTED --> CANCELLED : Seller stops within 5m
    DISPATCH_INTERCEPT_REQUESTED --> OUT_FOR_DELIVERY : Seller rejects or 5m expires
    DISPATCH_INTERCEPT_REQUESTED --> DELIVERED_PENDING_CONFIRM : Seller marks delivered
    DISPATCH_INTERCEPT_REQUESTED --> FAILED_HANDOVER : Delivery failed

    OUT_FOR_DELIVERY --> CANCELLED : Customer free cancel after missed ETA (+15m)
    OUT_FOR_DELIVERY --> FAILED_HANDOVER : Delivery failed
    READY_FOR_PICKUP --> FAILED_HANDOVER : No-show (2h post-ready or shop close)

    REJECTED --> [*]
    EXPIRED_NO_RESPONSE --> [*]
    CANCELLED --> [*]
    FAILED_HANDOVER --> [*]
```
**Key Rules (Diagram 3):**
- `cancel_origin` (`PREPARING` or `READY_FOR_PICKUP`) is stored on entry to `PREP_CANCEL_REQUESTED` so an Admin denial returns cleanly to the exact prior state and notifies both Customer and Seller.
- Seller actions (start preparing, mark ready/dispatched/handed over) are blocked while waiting in `MODIFICATION_REQUESTED`, `PREP_CANCEL_REQUESTED`, or `ADMIN_ESCALATED`, and the pickup no-show monitor is paused during escalation.
- Stock is automatically restored on any cancellation after `ACCEPTED` (or `AWAITING_CUSTOMER_ITEM_APPROVAL` if `origin != PLACED`). For `FAILED_HANDOVER`, stock restoration is a manual seller choice.
- Customer missed-slot free cancellation applies to delivery orders once Delivery Status enters `MISSED_SLOT_REVISED_ETA` (max 2 missed-slot flags total: 1 initial + 1 re-flag).

### Diagram 4: Separate COD Payment & Delivery Status Lifecycles
```mermaid
stateDiagram-v2
    state "Payment Status (COD)" as PAY {
        [*] --> COD_PENDING
        COD_PENDING --> COD_COLLECTED : Handover with cash received
        COD_PENDING --> DISCREPANCY_REPORTED : Handover with cash NOT received
        COD_PENDING --> NOT_APPLICABLE_CANCELLED : Cancelled, rejected, expired, or failed
        COD_COLLECTED --> DISCREPANCY_REPORTED : Customer reports mismatch within 2h
        DISCREPANCY_REPORTED --> UNDER_ADMIN_INVESTIGATION : Admin opens review
        UNDER_ADMIN_INVESTIGATION --> RESOLVED_ADJUSTED : Admin adjusts verdict
        UNDER_ADMIN_INVESTIGATION --> RESOLVED_CONFIRMED : Admin confirms record
        COD_COLLECTED --> [*]
        NOT_APPLICABLE_CANCELLED --> [*]
        RESOLVED_ADJUSTED --> [*]
        RESOLVED_CONFIRMED --> [*]
    }

    state "Delivery / Fulfilment Status" as DEL {
        [*] --> NOT_STARTED
        NOT_STARTED --> AWAITING_PICKUP : Pickup ready
        NOT_STARTED --> DISPATCHED_BY_SELLER : Delivery dispatched
        NOT_STARTED --> MISSED_SLOT_REVISED_ETA : Not dispatched by slot end + 15m
        DISPATCHED_BY_SELLER --> MISSED_SLOT_REVISED_ETA : ETA or slot end + 15m passed
        MISSED_SLOT_REVISED_ETA --> DISPATCHED_BY_SELLER : Dispatched with revised ETA
        MISSED_SLOT_REVISED_ETA --> MISSED_SLOT_REVISED_ETA : Revised ETA + 15m passed (max 1 re-flag)
        MISSED_SLOT_REVISED_ETA --> HANDED_OVER : Marked delivered
        DISPATCHED_BY_SELLER --> HANDED_OVER : Marked delivered
        AWAITING_PICKUP --> HANDED_OVER : Marked handed over
        NOT_STARTED --> NOT_FULFILLED_CANCELLED : Pre-dispatch cancel/reject/expire
        AWAITING_PICKUP --> NOT_FULFILLED_CANCELLED : Packed pickup cancelled
        DISPATCHED_BY_SELLER --> NOT_FULFILLED_CANCELLED : Intercepted
        MISSED_SLOT_REVISED_ETA --> NOT_FULFILLED_CANCELLED : Missed-slot cancel
        DISPATCHED_BY_SELLER --> FAILED_ATTEMPT : Delivery failed
        MISSED_SLOT_REVISED_ETA --> FAILED_ATTEMPT : Delivery failed
        AWAITING_PICKUP --> FAILED_ATTEMPT : Pickup no-show
        HANDED_OVER --> [*]
        NOT_FULFILLED_CANCELLED --> [*]
        FAILED_ATTEMPT --> [*]
    }
```

---

## 7. Allowed State Combinations & System Invariants

To enforce strict separation between Commercial Order Status, Payment Status, and Delivery Status (`OP-08`):

| Order Status | Allowed Payment Status | Allowed Delivery Status |
|---|---|---|
| `PLACED` | `COD_PENDING` | `NOT_STARTED` |
| `AWAITING_CUSTOMER_ITEM_APPROVAL` | `COD_PENDING` | `NOT_STARTED`, `MISSED_SLOT_REVISED_ETA` |
| `ACCEPTED`, `MODIFICATION_REQUESTED` | `COD_PENDING` | `NOT_STARTED`, `MISSED_SLOT_REVISED_ETA` |
| `PREPARING`, `PREP_CANCEL_REQUESTED`, `ADMIN_ESCALATED` | `COD_PENDING` | `NOT_STARTED`, `MISSED_SLOT_REVISED_ETA`, `AWAITING_PICKUP` *(pickup cancel only)* |
| `READY_FOR_PICKUP` | `COD_PENDING` | `AWAITING_PICKUP` |
| `OUT_FOR_DELIVERY`, `DISPATCH_INTERCEPT_REQUESTED` | `COD_PENDING` | `DISPATCHED_BY_SELLER`, `MISSED_SLOT_REVISED_ETA` |
| `DELIVERED_PENDING_CONFIRM`, `COMPLETED` | `COD_COLLECTED`, `DISCREPANCY_REPORTED`, `UNDER_ADMIN_INVESTIGATION`, `RESOLVED_ADJUSTED`, `RESOLVED_CONFIRMED` | `HANDED_OVER` |
| `REJECTED`, `EXPIRED_NO_RESPONSE`, `CANCELLED` | `NOT_APPLICABLE_CANCELLED` | `NOT_FULFILLED_CANCELLED` |
| `FAILED_HANDOVER` | `NOT_APPLICABLE_CANCELLED` | `FAILED_ATTEMPT` |

**Mandatory Backend Invariants:**
1. Delivery = `HANDED_OVER` always requires Payment ≠ `COD_PENDING` (enforced by the single-screen handover + cash prompt).
2. Payment = `COD_COLLECTED` cannot occur before handover.
3. Order = `COMPLETED` requires Delivery = `HANDED_OVER`.
4. `NOT_APPLICABLE_CANCELLED` is terminal and cannot be reopened.
5. Every state transition logs one immutable audit row (`actor`, `reason_code`, `timestamp`).

---

## 8. Consolidated Active Timer & Monitor Register (13 Entries: 8 Timers + 5 Flag Monitors)

| Type | Name | Duration | Starts When | Stops On | Outcome on Expiry | Rule Ref |
|---|---|---|---|---|---|---|
| **State Timer (1/8)** | **Seller Order Response** | **15 min** | `PLACED` (or next shop opening if after-hours scheduled) | Accept, Reject, Unavailable flag, Customer cancel | `EXPIRED_NO_RESPONSE` + notify both + seller reliability log | `OP-01`, `PBD-07` |
| **State Timer (2/8)** | **Pre-Prep Modification** | **10 min** | `MODIFICATION_REQUESTED` | Seller approves or rejects | Returns to `ACCEPTED` with original order kept | `D-20`, `PBD-16` |
| **State Timer (3/8)** | **Unavailable-Item Approval** | **10 min** | `AWAITING_CUSTOMER_ITEM_APPROVAL` | Customer approves or rejects | Full order `CANCELLED` (`CUS_NO_RESPONSE_UNAVAILABLE_TIMEOUT`) + restore stock if reserved | `OP-05`, `PBD-10` |
| **State Timer (4/8)** | **Prep Cancel — Seller Window** | **5 min** | `PREP_CANCEL_REQUESTED` | Seller accepts or rejects | Auto-escalates to `ADMIN_ESCALATED` (15-min Admin SLA starts) | `OP-03`, `PBD-08` |
| **State Timer (5/8)** | **Prep Cancel — Admin Window** | **15 min** *(T+20m cap)* | `ADMIN_ESCALATED` | Admin approves or denies | Auto-cancels (`CUS_PREP_CANCEL_TIMEOUT`) + restore stock + Admin SLA breach log | `OP-03`, `PBD-08` |
| **State Timer (6/8)** | **Dispatch Interception** | **5 min** | `DISPATCH_INTERCEPT_REQUESTED` | Seller stops delivery, rejects, or marks delivered/failed | Expires → remains `OUT_FOR_DELIVERY` (non-cancellable in transit) | `OP-04`, `PBD-09` |
| **State Timer (7/8)** | **Missed Delivery Grace** | **15 min** | Delivery ETA or slot end | Handover | Delivery → `MISSED_SLOT_REVISED_ETA`; prompts Revised ETA + customer free cancel (max 2 flags total: 1 initial + 1 re-flag) | `OP-07`, `PBD-12` |
| **State Timer (8/8)** | **Handover Issue Window** | **2 hours** | Seller marks `DELIVERED_PENDING_CONFIRM` | Window ends | Auto-completes if still pending; closes issue window; unlocks review unless `complaint_open` | `OP-06`, `PBD-11` |
| **Sweep Monitor (1/5)** | **Stuck: Accepted** | **30 min** | Slot start (or acceptance time for immediate orders) | Start preparing | Flag-only monitor → Seller reminder + Admin delayed tab | `MVP` |
| **Sweep Monitor (2/5)** | **Stuck: Preparing** | **60 min** | Start preparing (paused during escalation) | Ready / Dispatch | Flag-only monitor → Seller reminder + Admin delayed tab | `MVP` |
| **Sweep Monitor (3/5)** | **Stuck: Out for Delivery** | **3 hours** | Dispatch | Delivered / Failed / Cancel | Flag-only monitor → Seller reminder + Admin delayed tab | `MVP` |
| **Sweep Monitor (4/5)** | **Pickup No-Show Monitor** | **2h** or **Shop Close** *(+60m Admin flag)* | `READY_FOR_PICKUP` (paused during escalation) | Handover / Failed / Cancel | Prompts Seller to log `FAILED_HANDOVER`; flags Admin 60m later if unresolved | `PBD-14` |
| **Sweep Monitor (5/5)** | **COD Discrepancy Queue** | **24 hours** | `DISCREPANCY_REPORTED` | Admin opens review | Flag-only monitor → Admin overdue discrepancy badge | `MVP` |

---

## 9. Post-Launch & Out-of-Scope Boundaries

- **Urdu Voice Shopping (Post-Launch):** Separated service integrating into `CJ-01` after core marketplace stability; strictly barred from placing orders or inventing prices/stock. (`D-01`, `D-28`)
- **Platform-Owned Riders (Out of Launch Scope):** Kept isolated via the separate `Delivery Status` dimension so future rider assignment/tracking can attach without touching Order or COD Payment logic. (`D-03`, `OP-08`)

---

## 10. Important Assumptions & Open Issues

- **Important Assumptions:** All 8 MVP defaults listed in Section 2 are applied for clean implementation and testing. All monetary amounts are in PKR.
- **Open Business Issues:** `0` (`PBD-01`–`PBD-18` and `JRN-01`–`JRN-04` are resolved).
- **Technical Specifications (`PTS-01`–`PTS-10`):** Deferred to **Technical Architecture (`04_TECHNICAL_ARCHITECTURE.md`)** after PRD/MVP freeze.

---

## 11. Approval Status & File Location

- **Approval Status:** `APPROVED` — Explicitly approved by Product Owner; feeds directly into `docs/03_PRD_AND_MVP.md`.
- **File Location:** `docs/02_USER_JOURNEYS_AND_ORDER_LIFECYCLE.md`
