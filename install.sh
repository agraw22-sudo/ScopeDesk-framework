#!/bin/sh
set -eu
cd "$(dirname "$0")"
python3 -m venv .venv
.venv/bin/python -m pip install '.[full]'

printf 'Start ScopeDesk with "%s/.venv/bin/python" -m scopedesk --tui\n' "$PWD"
