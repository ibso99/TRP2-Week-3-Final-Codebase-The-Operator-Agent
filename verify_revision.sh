#!/usr/bin/env bash
# Verify the published revision locally. No Relay, hosted tracing or Ollama required.
set -euo pipefail
cd "$(dirname "$0")"
export FORGEFLOW_TRACING=false LANGSMITH_TRACING=false LANGCHAIN_TRACING=false LANGCHAIN_TRACING_V2=false
bash check.sh
for verifier in forgeflow_preflight replay_market5 verify_submission verify_usage verify_decisions verify_recovery verify_memory verify_platform; do
    printf '\n== %s ==\n' "$verifier"
    .venv/bin/python -B "tools/$verifier.py"
done
printf '\nAll local checks passed. No live sales or platform actions.\n'
