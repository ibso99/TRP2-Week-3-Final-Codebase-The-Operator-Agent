# What each specialist sees

The [Market 5 run](evidence/market5/result.json) recorded 169 local model calls over 28 simulated days with a scripted owner. Each role receives only the fields needed for its decision. The desk checks permissions and approvals separately.

## Inputs and budgets

These measurements come from Market 2.4.0. The peak is the largest serialized role input in bytes. The step points to the [offline reconstruction](traces/market5-replay/week.jsonl).

| Role | Model | Contents of one call | Calls | Peak / limit in bytes | Step |
|---|---|---|---:|---:|---:|
| Lead | `qwen3:4b-instruct` | Team, stage, goal, days left and remaining target | 77 | 151 / 520 | 42 |
| Research | `qwen3:8b` | Team, need, persona, concern, empty decision field and offer summaries | 30 | 793 / 920 | 27 |
| Outreach | `qwen3:4b-instruct` | Team, first name, need, purpose, permission, last contact, claim, concern and question options | 40 | 423 / 1,300 | 303 |
| Conversation | `qwen3:8b` | Team and current reply | 16 | 68 / 1,200 | 112 |
| Delivery | `qwen3:8b` | Team, product, signature flag, permission, scope, receipt reference and status check | 6 | 141 / 950 | 255 |

[Role definitions](registry/agents.json), [model settings](registry/model.json) and [profile selection](forge/orchestration/runtime.py) determine the fields. [Team.ask](forge/agents/team.py) checks compact, sorted UTF-8 JSON before inference. Oversized calls stop. The local graph allows 260 calls and 3,800 bytes per serialized system and user message pair. The [owner report](evidence/market5/owner.md) records 36,749 input and 1,970 output tokens. Local API fees were USD 0. Hardware and electricity costs were unmeasured.

## Sources and authority

[The simulator](forge/simulation/fixtures.py) supplies a public directory and separate buyer grants. Models propose choices in constrained JSON. [Graph nodes](forge/orchestration/workflow.py) record validated facts and the executor commits sandbox actions.

| Role | Source and permitted proposal | Excluded from the prompt |
|---|---|---|
| Lead | Owner goal, clock and job state → route or hold | Raw email, hidden buyer labels |
| Research | Directory and current offers → match or review | Private budget, other accounts |
| Outreach | Profile, contact history and approved questions → wording choice and private draft | Order and payment records |
| Conversation | Current inbound event → intent or review | Other threads, calendar authority, signing grants |
| Delivery | Offer, verified scope and receipt state → order, status check or review | Other teams, service credentials |

Market Research filters offers by need. An unmatched need exposes the full catalog for review. Research had only 127 bytes of headroom, so adding an offer warrants a size test. Conversation in both Intent and Market sees only the team and reply. Permissions and promises remain with the desk.

## What the split saved

[The evaluator](forge/evaluation/evidence.py) merges fields seen so far within each team and job, replacing repeated values. It compares this accumulated input with the role’s actual input at the same step.

| Same 169 calls | Context bytes | Inputs over the receiving role’s limit |
|---|---:|---:|
| Recorded role inputs | 43,040 | 0 |
| Accumulated fields, calculated offline | 76,439 | 29 |

The split saved **33,399 bytes (43.7%)**. The accumulated inputs were never sent to a model. Accuracy, latency and fees would require a separate comparison. The [Intent report](evidence/market5-intent/owner.md) and [scorecard](evidence/market5-intent/scorecard.json) cover 150 calls with different prompts and routing.

## Current facts across jobs

[Desk.compact](forge/desk.py) selects the latest unreplaced values for one team in a single query. A new value links the previous record to its replacement. This keeps commitments available even when a long history falls outside a role’s budget. A single large field can still exceed that budget.

| Scope | Authoritative records | Example |
|---|---|---|
| Business | Current offer revision, owner rules and approved templates | Check the price again before dispatch |
| Prospect | First name, fit, permission, promise and signature | For `t06`, permission changed through facts 92 → 108 → 109 |
| Work | Open question, due date, order reference and reminder hold | Signed fact 113 and receipt fact 140 support the day-7 update |

[GraphDesk](forge/orchestration/market_desk.py) joins these facts with the directory’s need, persona and objection. A question stored in Work takes precedence over a directory objection. Reopening a legacy session removes duplicate first names and fit labels from shared profiles. The desk keeps the current values.

Compare `t06` in [week one](memory/market5-replay/day-7.json) and [week four](memory/market5-replay/day-28.json). For a later return, the [scorecard](evidence/market5/scorecard.json) and [trace steps 347–350](traces/market5-replay/week.jsonl) show `t02` booking on day 20 after reminders on days 6 and 10.

## Forgetting and recovery

An opt-out suppresses contact and clears the next due action. Calling `env.desk.forget(team)` also erases the team’s prospect and work facts, keeps the stop, and leaves occupied calendar slots anonymous. It removes shared profiles, grants and activity. These databases commit separately. If shared cleanup fails, suppression is already durable and reopening the session retries deletion.

Historical jobs, traces, receipts, checkpoints, fixture files and previous exports remain. Use synthetic data only.

## Verify offline

```bash
.venv/bin/python -B -m unittest tests.test_context_revision -v
.venv/bin/python -B tools/replay_market5.py
```

[The paired baseline comparison](evals/revision/memory.json) tests corrected greetings, changed fit and forgotten records on three teams each. After reopening, the earlier build retained a profile, a grant and an activity record per forgotten team. The revised build retained none of those active records. Both preserved suppression and historical receipts.

[The four tests](tests/test_context_revision.py) cover a legacy profile, 80 updates each to a decision and an open question, a late approval after forgetting, and an interrupted cleanup. After restart, the **baseline** Conversation prompt still includes the original Friday promise. The test uses a simulated model response and checks role budgets.

[Replay](traces/market5-replay/provenance.json) checks 169 recorded inputs and schemas, 67 receipts, 30 archived order steps and the scorecard. It verifies 351 reconstructed trace steps and four memory snapshots without fresh inference.

## Sim Hours boundary

[The separate operator](forge/operator.py) can pass up to 1,500 characters of ambiguous mail to its classifier. The local measurements above give no live model counts. Hosted tracing requires `FORGEFLOW_TRACING=true` and a LangSmith API key. Keep tracing disabled for private runs and keep recordings, databases and credentials out of the submission.
