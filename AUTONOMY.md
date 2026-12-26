# What ForgeFlow may do

For the local [Market 5 trace](traces/market5-replay/week.jsonl), each line number equals its step. The [owner](market/owner.json) was scripted. The [receiver index](evidence/market5/receipt-index.json) records the effects. An approval and a receipt answer different questions.

| Authority | Business rule | Trace and independent check |
|---|---|---|
| Act alone | Use approved wording for a verified fit. Report pilot status only from the matching order. | First contact at 14–19. Status at 171–175 links to the t06 order at 146–147. [Order records](evidence/market5/order-steps.json) |
| Act and notify | Book a consented slot, follow up within the contact limit or execute an approved order. Write a durable owner notice. | Booking at 88–91, reminder at 141–142 and order at 146–147. [Work facts](memory/market5-replay/day-28.json) contain 7 + 12 + 3 notices. |
| Wait | Bind the decision to one exact proposal. A signed scope cannot authorize an order alone. | Template at 2–4, quote at 31–33 and order at 54–56. Refused discounts at 59 and 231 generated no receipts. |
| Never act | Honor stops and declines. Quarantine instructions that try to override policy. Hold unsupported fits. | Stops at 28, 228 and 264. Decline at 92. Unsupported fit at 27. The [market’s](market/teams.json) only hostile reply, t01, reached `never` at 60. Fact 55 records review. No later t01 receipt exists. |

The [audit](tools/verify_submission.py) checks each of 67 effects against the exact body, tier and commit. It checks all 22 notices, the grants for bookings and orders, approved templates and the owner’s change at 218 through the new t26 quote at 316–318. Local reports stay in the desk and trace.

**Separate rehearsals.** [Recovery trials](evals/revision/recovery.json) cover a pause, a stop during approval and three hostile replies. [Platform trials](evals/revision/platform.json) trace quarantine through a restart. The [live worker](docs/READINESS.md) could answer published list-price questions. Its recording cannot independently confirm the server’s full event history.

Authority categories follow the assignment’s use of [Feng, McDonald and Zhang, 2025](https://arxiv.org/abs/2506.12469).
