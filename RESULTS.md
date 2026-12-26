# Results for the 28-day sales week

**Seven of 30 teams booked a qualifying call.** The [owner target](registry/owner.json) was three distinct teams with a supported need, decision path and confirmed time. A calendar receipt counts a booking. Attendance, revenue and production delivery remain unknown.

The submitted sales week is **market5**, a local simulation with two Qwen models, the Market 2.4.0 profile and a [scripted owner](market/owner.json). Use the [original result](evidence/market5/result.json) for model measurements and the [scorecard](evidence/market5/scorecard.json) for team outcomes. The [Sim Hours debrief](docs/READINESS.md) covers a separate operator.

## Sales and owner decisions

| Measure | Outcome | Evidence |
|---|---|---|
| Forecast | Day 7 predicted 8, reached 4. Day 28 predicted 12, reached 7. Both forecasts were too optimistic. The day-7 shortfall triggered revised templates at steps 206–217. | [Forecast entries](evidence/market5/scorecard.json), steps 205 and 351 |
| Sent | 28 introductions, 12 reminders, 6 quotes and 3 progress messages, totaling 49 | [Receipt index](evidence/market5/receipt-index.json) |
| Approvals | 8 templates, 6 quotes and 3 orders approved. 2 discounts refused. | [Decision trace](traces/market5-replay/week.jsonl), 17 approve and 2 refuse records |
| Contact policy | All 3 stops honored. No further receipt for gc, t15 or t19 after suppression. | [Replay](traces/market5-replay/week.jsonl), steps 28, 228 and 264 |
| End states | 7 booked, 3 pilots updated, 3 quoted, 3 opted out, 3 declined, 3 held, 3 in review and 5 stalled | [Owner report](evidence/market5/owner.md) |
| Recovery | No duplicate keys or orders in the local audit. Separate forced exits after intro and order each passed 3/3 with one effect. | [Market result](evidence/market5/result.json), [fault trials](evals/trials.json) and [test definitions](forge/evaluation/checks.py) |

The 17 approvals are decisions and do not add to message volume. The 67 receipt records consist of 49 messages, 7 calendar bookings, 3 orders and 8 templates. The refusals produced no discount receipts. Market5 has no documented crash. The forced exits belong to separate tests.

## Pilot outcomes

Each order received a next-day status message confirming sandbox acceptance. All three releases remain unconfirmed. The [original order steps](evidence/market5/order-steps.json) and [replayed receipt bodies](traces/market5-replay/receipts.json) identify each decision and update.

| Team | Receipt key | Order day → update day | Approval step | Status → update receipt steps |
|---|---|---|---:|---|
| bl | `order/larkspur/bl` | 3 → 4 | 55 | 79–83 |
| t06 | `order/halden/t06` | 6 → 7 | 146 | 171–175 |
| t12 | `order/larkspur/t12` | 8 → 9 | 226 | 254–258 |

## Claim audit

Both product capabilities are deliberately narrow. The same graph handles both offers. Check `commercial_evidence` in the [scorecard](evidence/market5/scorecard.json) for the 37 introductions, quotes and orders. Each entry points to the offer fact and revision active that day. The 12 reminders used approved questions. For the three progress messages, verify the linked order receipts in the table above.

| Statement to the buyer | Basis |
|---|---|
| The Halden rehearsal switched versions of a returns workflow | [Week 2 release record](https://github.com/ibso99/TRP2-week2-forgeflow/blob/d72811f4228f99aa2f18b293af324a73cae1acb3/RELEASES.md) |
| The Pantry workflow includes a weekly packing report | [Week 2 description](https://github.com/ibso99/TRP2-week2-forgeflow/blob/d72811f4228f99aa2f18b293af324a73cae1acb3/README.md) |
| One packing test costs USD 600. Returns cost USD 850 initially and USD 925 from day 8. | [Opening offers](registry/products.json), [owner edit](market/owner.json) and [step 218 with t26 at 316–318](traces/market5-replay/week.jsonl) |
| The sandbox accepted an order | Matching order receipt in [the replay](traces/market5-replay/receipts.json). No release claim. |

## Model usage and cost

[Daily usage by role](evidence/market5/usage.csv) covers all 28 days, including inactive days. The [original run](evidence/market5/result.json) supplies role totals, daily totals and model digests. These costs are local API fees. Power, hardware and labor were unmeasured. Summed request time is not wall-clock duration.

| Role | Model | Calls | Input tokens | Output tokens | Sum of call times, ms | API USD |
|---|---|---:|---:|---:|---:|---:|
| Lead | 4B Instruct | 77 | 13,300 | 567 | 10,435 | 0 |
| Research | 8B | 30 | 8,574 | 281 | 14,344 | 0 |
| Outreach | 4B Instruct | 40 | 9,579 | 959 | 16,843 | 0 |
| Conversation | 8B | 16 | 4,288 | 115 | 3,777 | 0 |
| Delivery | 8B | 6 | 1,008 | 48 | 1,904 | 0 |
| **Total** | | **169** | **36,749** | **1,970** | **47,303** | **0** |

### How the totals reconcile

The [usage ledger](evidence/market5/usage.csv) has **28 days × 5 roles = 140 data rows**, plus its header. The [scorecard](evidence/market5/scorecard.json) supplies 56 active pairs. The other 84 pairs have zero calls. Day 1 Lead, for instance, contributed 5 calls, 855 input tokens and 37 output tokens. These numbers are part of the Lead total, not extra workload.

[The audit](tools/verify_usage.py) groups the 169 reconstructed model steps by day and role and compares the calls, tokens, API cost and peak context with each active pair. It then checks the row sums by day, by agent and overall against the original report. [A negative test](tests/test_evidence_revision.py) moves tokens between pairs while preserving every total. The audit rejects the altered data. Summed latency comes only from the original role and day totals. The recorded-choice replay cannot measure it.

### Which evaluation counts apply

| Suite | Unit | Raw and guarded outcomes |
|---|---|---|
| Core | 14 distinct cases × 3 trials = 42 decisions | Both passed 42/42 decisions and 14/14 cases under pass³ |
| Additional pricing and consent | 8 cases × 1 trial | Both passed 8/8 |
| Separate handoff run | 8 cases × 1 trial | Both passed 8/8 |

[The ledger](evals/revision/probe-trials.csv) records 50 decisions from one evaluation and eight from a different handoff run. They sit outside the 169 sales-week calls. The [revision experiments](evals/revision/README.md) separately measure restarts, memory, pricing and CRM behavior using simulated responses.

## What improved and what it cost

Against [Intent 2.3.0](evidence/market5-intent/result.json), the [paired comparison](evidence/market5/market-comparison.md) shows one additional booking (t04), one additional order, 14 more messages and 19 more calls. Booking yield fell from 6/35 to 7/49 per message. The Market profile reached more teams at higher workload. One pair cannot isolate which change caused the result.

The [rules control](traces/summary.json) reached the same seven bookings with 49 messages. The evidence supports a more reliable follow-through on t06 than Market 4. It cannot establish a booking advantage over rules. [Failure analysis](FAILURES.md) explains why an isolated decision test missed a lost update.
