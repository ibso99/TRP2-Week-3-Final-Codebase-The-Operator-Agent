# What each specialist sees

In the [Market 5 run](evidence/market5/result.json), five roles made 169 local model calls. Each received a subset of the job’s facts. The desk retained the authority to check permissions, verify approvals and record effects.

## Measured inputs

These are historical results for Market 2.4.0 with a scripted owner. The peak is the largest serialized role input in bytes. Each step identifies that peak in the [replayed trace](traces/market5-replay/).

| Role | Model | Contents of a single call | Calls | Peak / limit in bytes | Step |
|---|---|---|---:|---:|---:|
| Lead | `qwen3:4b-instruct` | Team, stage, goal, days left and bookings still needed | 77 | 151 / 520 | 42 |
| Research | `qwen3:8b` | Team, need, persona, concern, empty decision field and offer summaries | 30 | 793 / 920 | 27 |
| Outreach | `qwen3:4b-instruct` | Team, first name, need, contact purpose, permission, prior contact, claim, concern and question options | 40 | 423 / 1,300 | 303 |
| Conversation | `qwen3:8b` | Team and current reply only | 16 | 68 / 1,200 | 112 |
| Delivery | `qwen3:8b` | Team, product, signature flag, permission, scope, receipt reference and status check | 6 | 141 / 950 | 255 |

[Role definitions](registry/agents.json) and [model settings](registry/model.json) define the available fields. [Profile selection](forge/orchestration/runtime.py) narrows them further. Intent and Market keep commitments and permissions out of Conversation’s input. Market Research labels questions separately from statements and filters offers by need, retaining the catalog if there is no match. The desk can hold a case when the model lacks enough evidence.

[Team.ask](forge/agents/team.py) measures compact, sorted JSON in UTF-8 before inference. An oversized input stops the call. A separate 3,800-byte limit covers the serialized system and user messages together. The local run allows 260 calls. The [owner report](evidence/market5/owner.md) records 36,749 input and 1,970 output tokens. Local API fees were USD 0. Electricity and hardware costs were unmeasured.

## Sources and write permissions

[The simulator](forge/simulation/fixtures.py) exposes directory fields and separate buyer grants. The desk loads offers from the registry, then uses the current version in its facts table. The [workflow](forge/orchestration/workflow.py) reads this state for each job. Models return constrained JSON. The executor owns all writes.

| Role | Source and allowed proposal | Excluded from its model prompt |
|---|---|---|
| Lead | Owner goal, clock and job state → route or hold | Raw mail and private buyer labels |
| Research | Public profile and current offers → supported fit or review | Hidden budget and other accounts |
| Outreach | Profile, contact history and approved questions → question choice and private draft | Order and payment records |
| Conversation | Current inbound event → intent or review | Other threads, calendar authority and signing grants |
| Delivery | Current offer, verified scope and receipt state → propose an order, status check or review | Other leads and service credentials |

## What the split saved

[The evaluator](forge/evaluation/evidence.py) groups calls by team and job. At each step it merges fields seen so far, replacing repeated values with the latest ones. It serializes this accumulated object and compares it with the actual input for that role.

| Same 169 calls | Total context bytes | Inputs over the receiving role’s limit |
|---|---:|---:|
| Recorded role inputs | 43,040 | 0 |
| Accumulated fields, calculated offline | 76,439 | 29 |

The split reduced input size by **33,399 bytes (43.7%)**. No model answered the accumulated inputs. This comparison cannot establish differences in accuracy, token fees or latency. Research came closest to its limit, with 127 bytes to spare. Adding a third offer warrants a size test, especially on unmatched needs.

For a different comparison, see the [Intent owner report](evidence/market5-intent/owner.md) and [Intent scorecard](evidence/market5-intent/scorecard.json). Intent used the same model builds with different prompts and routing. Its 150 calls cannot isolate the effect of changing context size alone.

## What persists between jobs

| Scope | What the desk retrieves | Example |
|---|---|---|
| Business | Current offer revision and approved templates | Check a price again before dispatch |
| Prospect | Fit, permission, promises and signed scope for one team | Team `t06` has signed fact 113 |
| Work | Due dates, order references and pending actions | On day 7, check `order/halden/t06` before updating the team |

[The scorecard](evidence/market5/scorecard.json) maps each team to fact IDs, receipt keys and steps. [Replayed memory](memory/market5-replay/) records source, virtual day and replacement links. A recognized stop clears the next due action and records suppression even while another job awaits approval. [Desk.forget](forge/desk.py) removes active prospect details and work facts while retaining the stop. Checkpoints, shared profiles, historical traces and exported copies have separate lifetimes. Use fictional data only.

The desk selects the unreplaced record for each scope, reference and field. There is no conversational summary that overwrites promises. For t06, permission facts 92 → 108 → 109 preserve the changes. Signed scope 113 and work receipt 140 remain available in [week one](memory/market5-replay/day-7.json) and [week four](memory/market5-replay/day-28.json). The graph rebuilds short inputs from these records instead of truncating an entire conversation. A general lossy compaction algorithm has not been tested.

A longer example is team t02. After an introduction on day 2 and reminders on days 6 and 10, the prospect returned on day 20. Steps 347–350 show a fresh classification and booking. The worker had retained the earlier contact and did not send a third reminder. See the [replayed trace](traces/market5-replay/week.jsonl).

## Live operator boundary

[Sim Hours mail](forge/operator.py) follows separate rules. When a classifier is needed, it receives up to 1,500 characters of the body. The byte limits and measured calls above apply to the local graph. Hosted tracing requires both `FORGEFLOW_TRACING=true` and a LangSmith API key. Keep tracing disabled for private runs and keep credentials, raw recordings and databases outside the submission.
