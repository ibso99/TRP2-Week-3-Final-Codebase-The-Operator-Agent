#!/usr/bin/env bash
# Check one pilot and exercise downstream decisions even if the walk is held.
set -euo pipefail
cd "$(dirname "$0")"
umask 077
run="${1:-brightlearn3}"
if [[ $# -gt 2 || ! $run =~ ^[A-Za-z0-9][A-Za-z0-9_-]{0,60}$ || $run == brightlearn1 || $run == brightlearn2 || ( $# -eq 2 && $2 != --full ) ]]; then
    echo "Use bash verify_pilot.sh brightlearn3 [--full]" >&2
    exit 2
fi
py=.venv/bin/python
"$py" -m forge.graph walk --intent-trial --scripted-owner --run "$run"
"$py" -m forge.evaluation.walk --run "$run"
"$py" -m forge.graph handoffs --intent-trial --run "$run-probes"
"$py" -m forge.evaluation.pilot_check --run "$run"
if [[ ${2:-} == --full ]]; then
    "$py" -m forge.graph eval --intent-trial --run "$run-eval"
    "$py" -m forge.evaluation.langsmith_local --run "$run-eval" --strict
    echo "Full local regression PASS. No market or platform run started."
fi
