#!/usr/bin/env sh
set -eu
FABRICA_ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
if [ ! -x "$FABRICA_ROOT/.venv-cli/bin/python" ]; then
    printf '%s\n' 'Instale primeiro: python3 -m venv .venv-cli && .venv-cli/bin/pip install -r requirements-cli.txt' >&2
    exit 1
fi
exec "$FABRICA_ROOT/.venv-cli/bin/python" "$FABRICA_ROOT/run_cli.py" "$@"
