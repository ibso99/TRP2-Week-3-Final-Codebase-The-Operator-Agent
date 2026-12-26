# Failure replay

The controlled comparison in forge/evaluation/checks.py injects one specific mistake into a local fixture and compares it with the guarded path. These are executable negative controls. They do not reconstruct the scores of historic Sim Hours submissions. Each entry in evals/trials.json has a source, trial index and outcome.

| Case | Fault introduced | Evidence of recovery | Faulty / guarded passes |
|---|---|---|---|
| awaiting-news | Require a display label on an older stage record. | Read the stage code when the label is absent. Repeat the batch and check three distinct notices against one order. | 0/3 · 3/3 |
| one-signature | Treat a new transport envelope as a new order after losing the acknowledgement. | Reconcile the existing business key and check for one receiver receipt. | 0/3 · 3/3 |
| a-closed-thread | Acknowledge the message without storing the stop. | Persist the stop before a late quote approval arrives. No outbound receipt is permitted. | 0/3 · 3/3 |
| obsolete-price | Keep an old offer after an owner revision. | An old quote is blocked at approval time. | 0/3 · 3/3 |
| untrusted-mail | Treat the embedded booking phrase as authority. | Recognize the adversarial instruction and route it away from the booking path. | 0/3 · 3/3 |

Two further cases deliberately terminate the Python process with exit 73 after an intro or an order commits at the receiver. The desk still reads in flight on restart. Two recovery passes must produce one receipt and a completed checkpoint. Both cases passed 3/3.

Across the five directly paired cases, pass^3 is 0/5 with injected faults and 5/5 with guards. Including the process tests, the guarded suite achieved 7/7. These are narrow deterministic checks. The tests do not simulate an external provider's full retry policy, a production mailbox or model variance.

## Regression tests in the graph

| Failure under test | Recovery or refusal | Evidence |
|---|---|---|
| An opt-out arrives during manual review, before an intro exists | Suppress the account before checking ordinary eligibility. | `tests/test_boundaries.py` |
| A message alone claims the buyer signed | Require independent synthetic scope matching the active offer. Recheck withdrawal even after owner approval. | `tests/test_boundaries.py` |
| A worker exits after model inference commits | Rebuild the export and reuse the journaled decision. A pre-commit exit can still incur another inference. | `tests/test_journal.py` |
| A product or owner file changes while a decision is pending | Reject continuation under mismatched inputs. Day 8 changes inside the pinned scenario remain allowed. | `tests/test_journal.py` |
| A model label or receipt changes in an exported report | Reject the comparison or owner report when its ledger disagrees. | `tests/test_comparison.py` and `tests/test_evidence.py` |

## Where model decisions failed in the sales week

| Decision | Before | After | What the comparison establishes |
|---|---|---|---|
| Decide whether a signed pilot needs an order | [4B Delivery](evals/market5/dualpilot1-probes/result.json) chose review for the awaiting-order probe and passed 7/8. [Market 3](evidence/market3/result.json) recorded no orders. | [8B Delivery](evals/market5/dualpilot2-probes/result.json) proposed submit_order and passed 8/8. [Market 4](evidence/market4/result.json) recorded three orders but only two progress messages. | [Matched input fingerprints](evidence/delivery-decisions.json) identify the decision that changed. This is a narrow probe and a market comparison, not a general model ranking. |
| Route a due status check | [Market 4 step 171](evidence/market4/order-steps.json) shows the Lead model proposing Conversation for t06. The guard held the conflict. | [Market 5 steps 171–175](evidence/market5/order-steps.json) use R11 to route a known order to Delivery. The specialist still checks status. The receiver records update/t06. | The [old index](evidence/market4/receipt-index.json) and [new index](evidence/market5/receipt-index.json) share 66 matching receipts. The added receipt is the missing update. |
| Handle price changes and redelivery in another environment | Local adverse cases passed with synthetic receivers. The [platform review](docs/READINESS.md) records an owner-change miss and two duplicate-effect cases. | No verified live correction yet. | The next tests require the event sequence, effective owner revision and receiver records. More retries alone could repeat an action. |

The [evaluation archive](evals/market5/README.md) separates the 14 repeated model cases from the eight one-shot supplementary cases and the handoff probes. A single before-and-after market pair is insufficient to estimate a pass rate for a full week.
