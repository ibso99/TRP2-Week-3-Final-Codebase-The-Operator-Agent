#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
umask 077
if [[ ! -x .venv/bin/python ]]; then
    py=python3
    if command -v python3.12 >/dev/null 2>&1; then py=python3.12; fi
    "$py" -c 'import sys; sys.exit("Use Python 3.11 or newer.") if sys.version_info < (3,11) else None'
    "$py" -m venv .venv
fi
python_bin=.venv/bin/python
if ! "$python_bin" - <<'PY'
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

for file in ("requirements.txt", "requirements-dev.txt"):
    for line in Path(file).read_text().splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        name, pin = line.split("==")
        try:
            if version(name.split("[")[0]) != pin:
                raise SystemExit(1)
        except PackageNotFoundError:
            raise SystemExit(1) from None
PY
then
    "$python_bin" -m pip install --disable-pip-version-check -r requirements.txt -r requirements-dev.txt
fi
"$python_bin" -m pip check
"$python_bin" -m ruff check forge tests
"$python_bin" -m ruff format --check forge tests
"$python_bin" -m forge.verify
