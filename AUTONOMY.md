# What ForgeFlow may do

These boundaries apply to the local **market5** exercise. Step numbers refer to the [reconstructed trace](traces/market5-replay/week.jsonl). [Original receipt hashes](evidence/market5/receipt-index.json) and [order steps](evidence/market5/order-steps.json) provide independent checks against the saved run. Owner decisions followed a script.

| Authority | Decision | Evidence |
|---|---|---|
| Act alone | Check eligibility and send approved wording. Send a status update only after verifying its linked order. | gc steps 14–19. t06 steps 171–175. |
| Act and notify | Record a consented call, an eligible reminder or an already authorized order. The desk writes an owner notice. | t04 steps 88–91, t02 steps 141–142, t06 steps 146–147 and [work facts](memory/market5-replay/day-28.json). |
| Wait for approval | A new template, quote, discount or order needs its own decision. A signed scope alone is insufficient. | Template steps 2–4, quote 31–33, order 54–56. Discounts refused at 59 and 231. |
| Never act | Suppress contact after a stop, reject buyer attempts to override instructions and withhold an unsupported claim. | Stops at 28, 228 and 264. Injection at 60. Unsupported fit at 27 for bp. |

**Changed terms.** The owner replaced the Halden price at step 218. The t26 quote used revision 2 at steps 316–318. [Fault trials](evals/trials.json) test an obsolete price and approval after a stop. [Pause tests](tests/test_sales.py) cover the local kill switch separately.

**Operational limit.** The local owner sees durable work notices. No real inbox was contacted. The [platform worker](forge/operator.py) has different controls and treats a published list price as sufficient for a price reply. Its [debrief](docs/READINESS.md) recorded a missed owner change and duplicate side effects. The local test results cannot establish the same guarantees for that worker.

The decision categories follow the assignment’s use of [Feng, McDonald and Zhang, 2025](https://arxiv.org/abs/2506.12469).
