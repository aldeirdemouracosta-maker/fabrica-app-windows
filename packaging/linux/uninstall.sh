#!/usr/bin/env bash
# Remove o comando e o atalho do Fábrica. Configurações (~/.config/fabrica),
# dados (~/.local/share/fabrica) e o ambiente .venv do repositório são mantidos.
set -euo pipefail
rm -f "${HOME}/.local/bin/fabrica"
rm -f "${XDG_DATA_HOME:-$HOME/.local/share}/applications/fabrica.desktop"
echo "Comando e atalho removidos. Configurações e dados foram mantidos."
