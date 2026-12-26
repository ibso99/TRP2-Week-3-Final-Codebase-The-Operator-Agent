#!/usr/bin/env bash
# No market runs or remote connections. One local four-day pilot with a scripted owner.
set -euo pipefail
cd "$(dirname "$0")"
umask 077
run="${1:-brightlearn2}"
if [[ $# -gt 1 || ! $run =~ ^[A-Za-z0-9][A-Za-z0-9_-]{0,75}$ || $run == brightlearn1 ]]; then
    echo "Choose a new run name such as brightlearn2." >&2
    exit 2
fi
py=.venv/bin/python
if [[ ! -x $py ]]; then
    echo "Run bash check.sh in this project first." >&2
    exit 2
fi
if [[ -f graph_runs/brightlearn1/result.json ]]; then
    "$py" -m forge.evaluation.walk --run brightlearn1
fi
"$py" -m forge.graph walk --research-trial --scripted-owner --run "$run"
"$py" -m forge.evaluation.walk --run "$run" --strict
