# How ForgeFlow handles a sales event

The [local calendar](forge/simulation/calendar.py) creates one job per event. [LangGraph](forge/orchestration/workflow.py) uses the job ID as its thread. [LangChain](forge/agents/chains.py) sends a bounded task to ChatOllama. [Python checks](forge/agents/reasoning.py) validate each choice. One executor commits effects to the synthetic receiver, so every specialist faces the same policy.

| Specialist | Decision and tool | Boundary |
|---|---|---|
| Lead · `plan` | Route a new team to Research, verified fit to Outreach, a reply to Conversation or a pilot to Delivery | A conflicting route puts work on hold |
| Research · `match` | Match the stated need to a supported offer or request review | The desk requires a unique fit and checks hard conditions |
| Outreach · `compose` | Choose an approved question or withhold contact | The private draft stays private. Python renders the authorized wording |
| Conversation · `classify` | Classify the buyer’s reply | Booking and signed scope require separate simulated buyer records |
| Delivery · `submit_order`, `order_status` | Propose an order or check its status | An acceptance receipt supports a progress update. Release requires separate evidence |

Lead and Outreach use `qwen3:4b-instruct`. Research, Conversation and Delivery use `qwen3:8b`. The roles need different evidence. Research needs the catalog while Conversation needs the reply. [Scoped inputs](CONTEXT.md) used 43,040 bytes versus 76,439 with accumulated job fields across 169 calls. In the [handoff probes](FAILURES.md), switching Delivery to 8B resolved one missed order decision. There was no separate generalist trial.

Lead checks reminders and existing orders directly against the ledger. This saves a routing call and keeps a scheduled commitment independent of a second model decision.

## Approval and recovery

[Policy](registry/owner.json) can permit an action, require notification, wait for approval or forbid it. For example, a signed pilot needs current price approval and separate order approval. LangGraph pauses with a ticket bound to the run, job, proposal and action key. On resume, policy checks the decision and current permissions again. The local owner can answer manually. The paired runs used scripted decisions.

Each run has four SQLite files. `checkpoints.sqlite` preserves the next node and interrupts. `shared.sqlite` carries profiles and buyer grants across jobs. `desk.sqlite` holds facts, decisions and the model journal. `sandbox.sqlite` stores receiver receipts under unique action keys. A crash before journal commit can repeat inference. Retrying a committed order reuses its receipt. That guarantee depends on the receiving service.

## Trace one recovery

[Market 4](evidence/market4/order-steps.json) missed a day-7 update for t06. In Market 5 the Lead checked the saved due date, signed scope and order receipt under R11. Delivery chose `order_status` and the receiver recorded `update/t06`. Follow [steps 171–175](evidence/market5/order-steps.json) and [facts 113 and 140](memory/market5-replay/day-7.json). The [original report](evidence/market5/result.json) shows all three orders received updates. Weekly memory is an offline reconstruction.

## Changing the registry

[The registry loader](forge/desk.py) validates the three [JSON registries](registry/) against their schemas and rejects duplicate IDs. Use a fresh run for changed inputs.

- **Product.** Register a new ID, need, revision, price, audience, scope limits and evidence URL. Halden and Larkspur reuse the factory-v1 route. A new channel needs an adapter.
- **Rule.** Change a supported setting in owner.json and record the owner, scope and version. Test a stale decision. A new kind of rule needs a policy check in code.
- **Agent.** Register an ID, handler, version, fields, tools, exclusions and byte limit in agents.json. Set its model contract in model.json. An extra autonomous role also needs graph routing and a tested handler.

## Separate Sim Hours worker

[The operator](forge/operator.py) can write through MCP. Its mail graph starts at Conversation. Python routes the result to Control, Research, Outreach or Delivery. Only ambiguous mail may reach the configured Conversation classifier. Python selects the world tools, resolves recipient channels and checks owner tickets. [The inbox](forge/orchestration/operator_inbox.py) persists pending events and blocks recognized opt-outs by run and person. A Relay acknowledgement confirms receipt of an event. A booking or order needs its own world result.
