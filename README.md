# ForgeFlow Operator

ForgeFlow runs a sales desk for two fictional pilot offers. The local exercise follows 30 teams over 28 simulated days. In the archived **market5** run, seven teams booked qualifying calls against a goal of three. Three pilots received an order receipt and a next-day update. Neither attendance nor delivery was verified.

**Start with the [results](RESULTS.md), [owner report](evidence/market5/owner.md), [before-and-after tests](evals/revision/README.md) and [limitations](CLAIMS.md).** The local results and the Sim Hours debrief describe different systems and data.

## 1. Check the project without contacting the market

From this directory, use Python 3.12 on macOS or Linux. Python 3.11 is the minimum. The first check creates a virtual environment and may download the dependencies from [requirements.txt](requirements.txt) and [requirements-dev.txt](requirements-dev.txt). Leave credentials unset. Tests use temporary storage and local loopback servers.

```bash
bash verify_revision.sh
```

This command runs the [verification script](verify_revision.sh). The current code is tested locally against saved outputs. To rerun both code versions, use the [historical comparison instructions](evals/revision/README.md).

- `check.sh` checks dependencies, Ruff, unit and integration tests and 11 frozen **rules-only** outputs. The booking total printed here belongs to that control.
- `forgeflow_preflight.py` checks suppression, CRM outages, unapproved work and the global stop.
- `verify_usage.py` reconciles each call with the daily role ledger and the original reports.
- `verify_decisions.py` rebuilds the core, pricing and handoff [trial ledger](evals/revision/probe-trials.csv).
- `verify_recovery.py` forces worker exits and compares five paired safety cases. `verify_memory.py` and `verify_platform.py` check corrections, forgetting, CRM handoffs, price changes and hostile mail.
- `replay_market5.py` verifies the saved model inputs, choices, receipts, selected steps, scorecard and weekly snapshots. It runs the graph offline in temporary storage. It cannot measure current model quality. Use `--write` only when deliberately regenerating replay exports.
- `verify_submission.py` checks the original report hashes, decision counts, owner controls and links between claims, receipts and state. It does not contact the linked Week 2 repository.

If the original private run still exists on the same machine, `.venv/bin/python -B tools/verify_submission.py --original` also checks its scorecard, receipts, four weekly snapshots and trace against this export without copying private files. This optional check requires `graph_runs/market5`. The public archive works without it.

The dependency stack may print a LangSmith beta warning about `upload_runs` and a Pydantic warning about the MCP lifespan annotation. Check the test summary and exit code. The `check.sh` comparison also regenerates [offers and owner rules](forge/evaluation/report.py) from their registries in a temporary directory.

## 2. Read the evidence

| Question | Start here |
|---|---|
| How do agents divide work and recover? | [Architecture](ARCHITECTURE.md) and [context](CONTEXT.md) |
| What is being sold, and who can authorize it? | [Offers](OFFER.md), [rules](RULES.md), [autonomy](AUTONOMY.md) and [registries](registry/) |
| Which people and owner decisions were simulated? | [World extract](market/interim.json), [teams](market/teams.json) and [owner script](market/owner.json) |
| What changed across attempts? | [Failures](FAILURES.md), [run comparison](evidence/results.csv) and [evaluation archive](evals/market5/) |
| Which files are historical, derived or replayed? | [Evidence index](evidence/README.md) and [replay provenance](traces/market5-replay/provenance.json) |
| What does the separate platform operator do? | [Operator guide](docs/MARKET-READY.md) and [debrief review](docs/READINESS.md) |

## 3. Run a new local sales week

Start Ollama locally. Make these two tags available, then use a fresh run name. Pulling a missing model requires network access. Model tags can change, so compare the digests with [market5](evidence/market5/result.json) before interpreting differences.

```bash
ollama list
# If absent, run ollama pull qwen3:4b-instruct and ollama pull qwen3:8b
.venv/bin/python -m forge.graph check
.venv/bin/python -m forge.graph market --market-trial --scripted-owner --run reviewer1
.venv/bin/python -m forge.evaluation.evidence --run reviewer1
```

Read `graph_runs/reviewer1/evidence/owner.md` and `scorecard.json`. Keep this directory private. Use `.venv/bin/python -m forge.graph status --run reviewer1` to inspect progress and `.venv/bin/python -m forge.graph resume --run reviewer1` to continue unchanged work. Use the [manual decision exercise](docs/APPROVALS.md) to practise refusing an approval. To evaluate both profiles with the scripted owner, use `bash verify_market.sh pair1`. It runs the evaluation first and reuses completed runs under the chosen names.

## 4. Keep the two execution paths separate

**Local graph.** LangGraph schedules five specialists and saves checkpoints in SQLite. LangChain calls Ollama through ChatOllama. Lead and Outreach use `qwen3:4b-instruct`. Research, Conversation and Delivery use `qwen3:8b`. Python validates decisions and writes to a synthetic receiver. The LangSmith evaluation SDK scores saved decisions locally. Hosted tracing is optional and should stay off when handling private material.

**Sim Hours.** `forge.relay` performs contract preflight. `forge.operator` is a separate MCP client that **can write to a simulation**. Its Python routes handle most mail. Only ambiguous messages may need the Conversation classifier. Never start a listener to reproduce this repository’s local evidence. One listener and one desk must own an active platform session.

## Credits and scope

Project-specific work includes the market fixtures and owner script, role and product definitions, policy checks, graph routing, approval and receipt storage, MCP adapters, tests, replay tools and reports. Ibsa Nuru developed ForgeFlow with AI-assisted implementation, debugging and documentation. The offers reuse the project’s [Week 2 evidence](OFFER.md). The [Week 3 extract](market/interim.json) supplies starting profiles and rules for a separate synthetic market.

Framework dependencies supply model adapters, graph execution, checkpoint storage, evaluation and MCP transport. See the [engineering references](docs/ENGINEERING.md) for their sources. The Sim Hours service, Qwen weights and Ollama runtime are external dependencies. Model files, keys, private logs and live session data are excluded.
