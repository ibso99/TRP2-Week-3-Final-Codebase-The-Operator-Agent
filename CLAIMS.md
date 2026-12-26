# Claims and limits

| Claim | Evidence and boundary |
|---|---|
| Five specialists use two model builds in the local sales week. | [Original result](evidence/market5/result.json), [recorded choices](evidence/market5/offline-decisions.json) and [routing](forge/orchestration/workflow.py). The scripted owner, deterministic gates and receiver are separate from model judgment. |
| The exercise reached seven bookings and three accepted pilot orders. | [Owner report](evidence/market5/owner.md), [scorecard](evidence/market5/scorecard.json) and [receipt index](evidence/market5/receipt-index.json). The 30 teams are synthetic. Attendance, payments, delivery and real sales are unverified. |
| Scoped inputs used 43.7% fewer bytes than accumulating the same job fields. | [Context calculation](CONTEXT.md) and [evaluator](forge/evaluation/evidence.py). This measures serialized context. No comparison with a separately run generalist agent was performed. |
| Local approvals, suppression and restart tests passed within their fixtures. | [Autonomy](AUTONOMY.md), [fault trials](evals/trials.json) and [checks](forge/evaluation/checks.py). Receiver reconciliation depends on unique keys. A crash before the model journal commits can repeat inference. |
| Both registered product claims have narrowly defined sources. | [Offers](OFFER.md) and [commercial evidence](evidence/market5/scorecard.json). A URL check alone cannot verify a capability. The owner must review the underlying evidence. |
| API fees in market5 were USD 0. | [Agent and day totals](evidence/market5/result.json) and [daily ledger](evidence/market5/usage.csv). Local compute is unpriced. No paid-provider budget enforcement or live model cost is demonstrated. |
| Saved choices permit offline reconstruction. | [Provenance](traces/market5-replay/provenance.json) and [replay code](tools/replay_market5.py). The original summaries, fingerprints and selected steps survive. The 351-step log and weekly memory are reconstructions. Raw prompts, original databases, full historical timestamps and private suggestions are absent. |
| The platform operator performs simulated writes. | [Operator code](forge/operator.py) and [transcribed feedback](docs/READINESS.md). The live run is a separate rules-led graph. The debrief cannot establish which model calls occurred. |

## Remaining gaps

- **Platform correctness.** The second debrief flags MW-12, MW-17 and MW-18 outcomes and MW-16 and MW-18 duplicates. The exact effects and their causes remain unresolved. Acknowledged Relay events do not prove a business effect. A network interruption can exceed the reply deadline.
- **Authority.** Locally, R05 requires separate quote approval. The platform worker answers a standard list-price inquiry from owner terms, escalates discounts and holds ambiguous terms. The positive order-approval fields are tested on synthetic responses. Their availability in live approvals is unverified. Outstanding offers are not automatically reissued on every owner change. Full calendar and delivery lifecycle events are incomplete.
- **Contact scope.** The local market models one main contact per team. [Booking and signature guards](forge/agents/reasoning.py) check the simulated wording, so novel paraphrases can be missed. Live suppression is scoped by run and person. Multiple identities, every possible stop phrase, arbitrary injected instructions and cross-run suppression remain unproven. Historical traces, backups and shared state require separate retention controls.
- **Extensibility.** Product records reuse an existing delivery adapter. New tools, specialist routing and novel owner constraints require code and tests. The shared profile and the desk both retain some fields such as first name and product fit. Erasure in the desk does not guarantee erasure in the shared profile. The current system uses structured retrieval instead of a tested general-purpose summarizer. Repeated model prompts and deterministic injected faults are limited tests of robustness.
- **Provenance.** The exact historical code commit for the supplied market5 export is unavailable. The current code reproduced the archived decisions and receipt checks. That does not identify the original commit or guarantee identical fresh generation. No private logs or external attachments are needed to inspect the local evidence.

## Decision for the owner

Keep this system in a sandbox. Require a practice replay showing a changed offer handled at its effective time, a single receiver receipt after a lost acknowledgement, a verified owner decision and a persistent stop across restart. Require an explicit rule for list-price replies and a retention and spending policy before granting more authority.
