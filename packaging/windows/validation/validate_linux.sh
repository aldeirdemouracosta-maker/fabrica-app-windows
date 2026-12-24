#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")/.."
python3 -m venv --without-pip .venv-cli
if ! .venv-cli/bin/python -m pip --version >/dev/null 2>&1; then
    curl --connect-timeout 15 --max-time 60 -fsSL https://bootstrap.pypa.io/get-pip.py -o .venv-cli/get-pip.py
    .venv-cli/bin/python .venv-cli/get-pip.py
fi
.venv-cli/bin/python -m pip install -r requirements-cli.txt 'pytest>=8,<9'
.venv-cli/bin/python -m pytest tests/test_terminal.py tests/test_agent.py tests/test_ai_router.py tests/test_task_router.py -q --junitxml=docs/audit-desktop/testes-linux.xml
.venv-cli/bin/python run_cli.py --help
