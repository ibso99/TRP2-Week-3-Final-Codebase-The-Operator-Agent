# Evidence guide

## What was recorded

The original local export contained 18 named runs. [results.csv](results.csv) gives the run names, model assignments, totals and probe outcomes. Earlier single-model runs use the same tag across roles. A blank cell means the measure was unavailable or inapplicable.

The byte-preserved selection came from `ForgeFlow-Simulation-Handoff.zip`. The 42 entries in [SOURCES.sha256](SOURCES.sha256) were checked against that archive's SHA256SUMS. Paths in this list are relative to the repository root. `evidence/runs/<name>` became `evidence/<name>` for markets and walkthroughs. Evaluation and probe folders moved to [evals/market5](../evals/market5/). These hashes check consistency with the selected export. They do not authenticate a model provider.

| Evidence | How to use it |
|---|---|
| [Market 5 result](market5/result.json), [owner view](market5/owner.md) and [scorecard](market5/scorecard.json) | Original two-model run with a scripted owner. Check model digests, receipt keys, scope of commitments and team outcomes. |
| [Intent](market5-intent/result.json) and [paired comparison](market5/market-comparison.md) | Same role assignments, different routing and instructions. This comparison is within the pair. |
| [Delivery decisions](delivery-decisions.json), [Market 4](market4/order-steps.json) and [Market 5](market5/order-steps.json) | Follow the missing day-7 update. The selected traces and [receipt index](market5/receipt-index.json) are original. |
| [Evaluation](../evals/market5/market5-eval/langsmith-local.json) and [separate probes](../evals/market5/dualpilot2-probes/result.json) | Read the denominator for each suite. The handoff probes cover additional transitions. |
| [Usage by day and role](market5/usage.csv) | Derived from the original scorecard. Rows marked `no_calls` represent no recorded activity for that role and day. |

## What was reconstructed

[Recorded decisions](market5/offline-decisions.json) select the archived market5 choices, model tags, message and schema fingerprints, token counts and expected receipt digest. [The replay](../tools/replay_market5.py) reconstructs the inputs, checks their fingerprints and returns each saved choice in order. A substitute stands in for private draft text. Replay uses distinct model digest labels and zero model latency. Refer to the original result for timings.

The [351 steps](../traces/market5-replay/week.jsonl), [67 receipts](../traces/market5-replay/receipts.json) and [four snapshots](../memory/market5-replay/) were regenerated offline. All receipt hashes, the ordered list digest and 30 archived order steps matched. The [verification record](../traces/market5-replay/provenance.json) identifies what was checked. There were no original full-week snapshots in the supplied export against which to compare every fact. The original reports refer to private run databases and relative files from the Mac. Those references describe the source run. Use the replay folders here for the reconstructed trail.

[Recorded probes](../evals/revision/recorded-probes.json) select 50 evaluation choices and eight handoff choices from the same decision export. [The trial ledger](../evals/revision/probe-trials.csv) reconstructs the case and repetition for each choice. These files and the [paired revision experiments](../evals/revision/README.md) are additional evidence outside the original 42-file manifest.

## Other evidence

[Root traces](../traces/week.jsonl), [root memory](../memory/week-4.json), [root evaluation trials](../evals/trials.json) and their companion files are a separate rules-only control. They are preserved for exact reproduction by `bash check.sh`. The [platform debrief review](../docs/READINESS.md) is a transcription and analysis of supplied feedback, separate from all these local runs. No raw Relay logs, private prompts, operator tokens or SQLite databases belong here.
