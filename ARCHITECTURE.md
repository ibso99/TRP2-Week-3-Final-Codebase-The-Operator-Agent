# How ForgeFlow handles a sales event

The [local calendar](forge/simulation/calendar.py) creates one job per event. [LangGraph](forge/orchestration/workflow.py) uses the job ID as its thread. [LangChain](forge/agents/chains.py) sends each specialist a bounded task through ChatOllama. [Python checks](forge/agents/reasoning.py) validate each proposal. One executor commits actions to a synthetic receiver.

| Role and local tool | Decision | Limit |
|---|---|---|
| Lead · `plan` | Route new teams to Research, verified fits to Outreach, replies to Conversation and pilots to Delivery | Hold conflicting routes |
| Research · `match` | Choose a supported offer | Escalate unclear fit or unsupported conditions |
| Outreach · `compose` | Select an approved question or withhold contact | Python renders approved wording. The model’s draft stays private |
| Conversation · `classify` | Identify buyer intent | A separate buyer record must verify consent or signature |
| Delivery · `submit_order`, `order_status` | Propose an order or check its status | An acceptance receipt permits a progress update. Release requires separate proof |

Lead and Outreach use `qwen3:4b-instruct`. The other roles use `qwen3:8b`. Delivery’s switch to 8B corrected a missed order in a [matched probe](evidence/delivery-decisions.json). Splitting the work adds handoffs but limits exposure. Across 169 calls, [role inputs](CONTEXT.md) used 43,040 bytes versus 76,439 for accumulated job fields. The comparison measures size only.

Lead coordinates competing jobs. Research handles fit so Outreach can reuse one verified offer without needing the full catalog. Conversation interprets replies separately from Delivery because a buyer message cannot grant order authority. One executor keeps every specialist subject to the same permission and receipt checks. The [control audit](tools/verify_submission.py) reconciles 67 effects, including 22 owner notices. The [rules control](traces/summary.json) matched the seven bookings, so additional handoffs need a reliability benefit to justify their cost.

## Approval and recovery

[Policy](registry/owner.json) can permit, notify, pause or forbid. A signed pilot needs current price approval and separate order approval. LangGraph pauses with a ticket bound to the run, job, proposal and action key. On resume, policy rechecks the decision and permissions. The paired runs used scripted owners. Manual review is available.

| Local file | Responsibility |
|---|---|
| `desk.sqlite` | Current facts, including first name and fit, approval decisions and model journal |
| `shared.sqlite` | Directory attributes, independent buyer grants and activity across jobs |
| `checkpoints.sqlite` | Next graph node and pending interrupts |
| `sandbox.sqlite` | Receiver receipts keyed by logical action |

[The desk](forge/orchestration/market_desk.py) joins current facts with directory fields for each team. A committed stop survives interrupted cleanup. The [restart tests](tests/test_context_revision.py) verify that a late approval cannot revive forgotten work. A crash before journaling can repeat inference. Reusing a committed order receipt depends on receiver support.

## Trace a missed update

In [Market 4](evidence/market4/order-steps.json), Lead chose Conversation for an existing order. The guard held the conflict. Market 5 uses ledger checks for due reminders and orders. For `t06`, R11 verified the due date, signature and receipt. Delivery chose `order_status` and the receiver recorded `update/t06`. Follow [steps 171–175](evidence/market5/order-steps.json) and [reconstructed facts 113 and 140](memory/market5-replay/day-7.json). The [offline replay](tools/replay_market5.py) verifies all 169 recorded inputs and 67 receipts.

## Extending the registry

[The loader](forge/desk.py) validates [registries](registry/) against schemas and rejects duplicate IDs. Start a fresh run after changes.

- **Product** — Register need, audience, limits, revision, pricing and evidence. Halden and Larkspur share `factory-v1`. A new channel needs an adapter.
- **Rule** — Version the owner, scope and setting. Test stale approvals. New rule types require policy code.
- **Agent** — Register handler, tools, fields, exclusions, budget and model contract. New roles require graph routing and tests.

## Sim Hours worker

[The MCP operator](forge/operator.py) uses a separate mail graph. Conversation applies rules first and may ask its classifier about ambiguous mail. Python routes to Control, Research, Outreach or Delivery and selects world tools. [The inbox](forge/orchestration/operator_inbox.py) persists events and blocks opt-outs by run and person. Relay acceptance confirms receipt of an event. Each business outcome needs a world receipt.
