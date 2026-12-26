#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
umask 077
name="${1:-}"
if [[ $# != 1 || ! "$name" =~ ^[A-Za-z0-9][A-Za-z0-9_-]{0,62}$ ]]; then
    echo "Use bash evaluate.sh trial1 with a short run name." >&2
    exit 2
fi
if [[ ! -x .venv/bin/python ]]; then
    echo "Run bash check.sh first." >&2
    exit 2
fi
.venv/bin/python -m forge.graph check
.venv/bin/python -m forge.graph eval --run "$name-baseline"
.venv/bin/python -m forge.graph eval --candidate --run "$name-candidate"
.venv/bin/python -m forge.evaluation.compare --run "$name"
