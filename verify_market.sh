#!/usr/bin/env bash
# Compare Intent and Market with the same model assignments and scripted owner.
set -euo pipefail
cd "$(dirname "$0")"
umask 077
run="${1:-market3}"
if [[ $# -gt 1 || ! $run =~ ^[a-zA-Z0-9][a-zA-Z0-9_-]{0,60}$ || $run == market1 ]]; then
    echo "Use bash verify_market.sh market3 or choose another short run name." >&2
    exit 2
fi
py=.venv/bin/python
if [[ ! -x $py ]]; then
    echo "Run bash check.sh first." >&2
    exit 2
fi

evaluation="${run}-eval"
baseline="${run}-intent"
# The original market2 used market1 as its baseline. Replay that saved pair offline.
if [[ $run == market2 && -f graph_runs/market2/result.json && ! -e graph_runs/$baseline ]]; then
    baseline=market1
fi
needs_models=false
for name in "$evaluation" "$baseline" "$run"; do
    if [[ -L graph_runs/$name || -L graph_runs/$name/evidence ]]; then
        echo "Use a regular local run directory for $name." >&2
        exit 2
    fi
    if [[ ! -f graph_runs/$name/result.json ]]; then
        needs_models=true
    fi
done

if [[ $baseline == market1 ]]; then
    if [[ $needs_models == true || ! -f graph_runs/market1/evidence/scorecard.json || ! -f graph_runs/market2/evidence/scorecard.json ]]; then
        echo "The saved market1 and market2 comparison is incomplete. Use a fresh name such as market3." >&2
        exit 2
    fi
    echo "Replaying the saved market1 and market2 results offline."
else
    if [[ $needs_models == true ]]; then
        "$py" -m forge.graph check
    fi
    "$py" -m forge.graph eval --market-trial --run "$evaluation"
fi
"$py" -m forge.evaluation.langsmith_local --run "$evaluation" --strict

if [[ $baseline != market1 ]]; then
    "$py" -m forge.graph market --intent-trial --scripted-owner --run "$baseline"
    "$py" -m forge.evaluation.evidence --run "$baseline"
    "$py" -m forge.graph market --market-trial --scripted-owner --run "$run"
    "$py" -m forge.evaluation.evidence --run "$run"
fi
"$py" -m forge.evaluation.market_compare --before "$baseline" --after "$run"
