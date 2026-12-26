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

## Why the controls exist

| Business decision | Why it failed | What the control costs |
|---|---|---|
| Let a label trigger progress mail so status messages are readable. | A missing display label hid a valid status. Later, even after fixing the label, Market 4 showed that a routing model could still hold a due update. | Read the stage code and the order receipt, then reserve Delivery for due work. This adds a lookup and a fixed routing rule. A delayed update can otherwise look like a stalled pilot. |
| Retry after an acknowledgement disappears so a signed pilot can proceed. | Treating the second delivery as a new order can allocate capacity twice. | Persist an action key, check the receiver and hold an ambiguous order for review. This adds storage and can delay work when the receiver is unavailable. |
| Serialize ordinary mail behind approvals so one thread owns the decision. | A queued opt-out could arrive before approval but take effect only after a quote was sent. | Commit suppression first, then recheck before dispatch. That can discard approved work and forgo a possible sale. |

[Paired recovery records](evals/revision/recovery.json) show why the final state alone was misleading. In the first stop trial, both branches end with permission set to stop. Only the faulty branch has a quote receipt. For the introduction crash, both branches report completion, but only the guarded branch has exactly one receiver key. The fresh-key failures are deliberately injected. [The driver](tools/verify_recovery.py) checks both the suspended graph and independent receiver before recovery.

[Paired memory tests](evals/revision/memory.json) exposed another decision that failed. Caching name and fit in both the desk and profile made a follow-up fast to assemble, but stale copies blocked a corrected greeting and allowed an obsolete reminder. Rebuilding the view from current facts adds a lookup. Across three teams per case the revised code corrected the greeting, prevented the obsolete reminder and removed active shared records on reopening. Each case moved from 0/3 to 3/3. Historical receipts and traces remain.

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
| Handle price changes and redelivery in the platform worker | The [field review](docs/READINESS.md) identified two same-stage CRM pairs and an owner change. Both the handoff and returning-buyer tests failed 3/3 times on the previous commit. | The revised worker passed 3/3 in each test. Quarantine stayed at 3/3. | [Receiver comparisons](evals/revision/platform.json) isolate these regressions. A live correction remains unverified. |

The [evaluation archive](evals/market5/README.md) separates the 14 repeated model cases from the eight one-shot supplementary cases and the handoff probes. A single before-and-after market pair is insufficient to estimate a pass rate for a full week.
