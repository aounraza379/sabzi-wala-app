# ROADMAP - demo slice first
Goal: one flow end to end through the API: guest browses shops -> customer adds to cart -> places COD order -> seller accepts -> seller hands over (cash received) -> order COMPLETED.
For the demo, approve the test seller with SQL; admin screens come later.

| Task | Content | Risk |
|---|---|---|
| 1B | Geography + guest discovery (06 section 4) + account endpoints (06 section 3) | low |
| 2 | Seller onboarding/profile/availability/hours/areas + catalogue/stock + cart (06 sections 5, 6) | low-medium |
| 3 | POST /orders checkout with idempotency and 3-order cap (06 sections 7, 7.1) | HIGH, review |
| 4 | Accept/reject/start-preparing/ready/dispatch/handover/failed-handover/cancel (06 sections 8.1, 8.3) + order views | HIGH, review |
| 5 | Worker: OP01 timer + notification outbox + other timers (06 section 11) | HIGH, review |
| 6 | Disputes, reviews, notifications feed (06 section 9) | HIGH for disputes, review |
| 7 | Admin APIs (06 section 10) | medium; permission matrix needs review |
| 8+ | React admin, Flutter Seller, Flutter Customer, E2E | by screen: low |

Skip all FYP Stretch endpoints until the demo slice works.
