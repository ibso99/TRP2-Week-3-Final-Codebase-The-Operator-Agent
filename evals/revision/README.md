# Reproducing the revision

From the repository root, run `bash verify_revision.sh`. This runs the test suite, the rules control, offline preflight, Market 5 reconstruction and these checks. It uses local fixtures and recorded decisions. Initial dependency installation may require network access. No model download, API key or Relay is needed.

## Which runs count

| Question | Unit and observed outcome | Evidence |
|---|---|---|
| Did the recorded model proposals pass the repeated probes? | 14 core cases × 3 = 42 decisions. Both raw and guarded results passed all 3 trials for each of the 14 cases. | [Trial ledger](probe-trials.csv), [original local LangSmith summary](../market5/market5-eval/langsmith-local.json) |
| Did the separate probes pass? | 8 pricing and consent checks once each, plus 8 handoff checks once each. Both suites passed 8/8. | [50-call evaluation](../market5/market5-eval/result.json) and [8-call handoff run](../market5/dualpilot2-probes/result.json) |
| Were the right actions committed? | The submitted local week recorded 169 model calls and 67 receiver receipts. The other probes are excluded from that workload. | [Market 5 result](../../evidence/market5/result.json), [receipt index](../../evidence/market5/receipt-index.json) |
| Can the graph survive interruption safely? | Five paired cases × 3 trials. The guarded branches met the invariant 15 times and the deliberately faulty branches never did. | [Recovery pairs](recovery.json) |
| How did the previous and revised code compare? | Three memory cases and three platform cases, each tested three times per build. Results below. | [Memory trials](memory.json) and [operator trials](platform.json) |

**Decision provenance.** [Recorded probes](recorded-probes.json) selects the two runs from the original local handoff’s decision export. Each row contains the role, model, input and schema fingerprint, chosen label and token counts. [The verifier](../../tools/verify_decisions.py) reconstructs prompts, checks fingerprints in order, reapplies guards, checks expected labels and repeats, and scores locally with uploads disabled. The CSV is a reconstruction. Its call number restarts for each run. The core suite occupies calls 1–42 of `market5-eval`. Pricing occupies calls 43–50. `dualpilot2-probes` is a separate run with the Intent profile. Acceptance of a recorded label does not measure fresh generation.

**Fault controls.** [The recovery test](../../tools/verify_recovery.py) uses two copies of each closed starting state. In six trials a subprocess actually exits after receiver acceptance and before local finalization. The faulty branch reissues the action under a fresh key. The other cases vary the timing of a stop, the timing of a pause and the hostile wording. [The original five fault comparisons](../trials.json) exercise the interim scenarios separately. Neither set is a historical release comparison.

## Paired release comparison

The scripts run the selected source files from each build in isolated processes against the same fixtures. They check the file digests before running the historical code. The memory experiment uses three synthetic accounts and the baseline prompt profile. The operator experiment varies message redelivery, price announcements and hostile language. All results are local.

| Required outcome per trial | Earlier | Revised |
|---|---:|---:|
| Corrected greeting on one eligible reminder | 0/3 | 3/3 |
| No stale reminder after the product fit changes | 0/3 | 3/3 |
| No active profile, grant or activity left after forgetting and reopening | 0/3 | 3/3 |
| One CRM handoff with two retained reasons, then legitimate re-entry | 0/3 | 3/3 |
| Rejected approval remains closed and the returning buyer gets current terms | 0/3 | 3/3 |
| Hostile input quarantined across restart with no stage, booking, approval, order or send attempt | 3/3 | 3/3 |

By default [verify_memory.py](../../tools/verify_memory.py) and [verify_platform.py](../../tools/verify_platform.py) rerun the current source and check the saved comparison. To rerun both builds from a clone containing the [previous commit](https://github.com/ibso99/TRP2-Week-3-Final-Codebase-The-Operator-Agent/commit/ad2e8c0abecea957f47bb962fd21b95416b3f86c), use a temporary directory.

```bash
before=$(mktemp -d)
git archive ad2e8c0abecea957f47bb962fd21b95416b3f86c forge | tar -x -C "$before"
.venv/bin/python -B tools/verify_memory.py --before-dir "$before"
.venv/bin/python -B tools/verify_platform.py --before-dir "$before"
```

Three trials expose these particular regressions. They cannot estimate production reliability or predict a Sim Hours grade. Neither full 28-day profile was repeated three times.
