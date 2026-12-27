#!/usr/bin/env bash
# Execução manual. A criação do Codespace não inicia a compilação longa.
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="$HOME/.local/bin:$PATH" QT_QPA_PLATFORM=offscreen
export FABRICA_BUILD_DIR="${FABRICA_BUILD_DIR:-$HOME/.local/share/fabrica-rattle-preview}"
mkdir -p "$FABRICA_BUILD_DIR/evidence"
log=$(mktemp "$FABRICA_BUILD_DIR/evidence/run-XXXXXXXX.log")
echo "Registro: $log"
exec > >(tee -a "$log") 2>&1
trap 'rc=$?; echo "Fim UTC $(date -u +%FT%TZ), código $rc"' EXIT
date -u +%FT%TZ
git rev-parse HEAD 2>/dev/null || true
bash rattle/linux.sh check
python3 - <<'PY'
from pathlib import Path
import os, shutil, sys
total=int(Path('/proc/meminfo').read_text().split('MemTotal:')[1].split()[0])*1024
for item in ['/sys/fs/cgroup/memory.max','/sys/fs/cgroup/memory/memory.limit_in_bytes']:
    path=Path(item)
    if path.is_file() and path.read_text().strip().isdigit():
        total=min(total,int(path.read_text()))
free=shutil.disk_usage(os.environ['FABRICA_BUILD_DIR']).free
print(f'RAM efetiva {total / 2**30:.2f} GiB, disco livre {free / 2**30:.2f} GiB')
if total < 30*2**30:
    sys.exit('RAM insuficiente. Selecione a classe de 32 GiB ou superior.')
if free < 12*2**30:
    sys.exit('Libere 12 GiB para a ferramenta e dependências.')
PY
bash rattle/linux.sh build
sha256sum "$FABRICA_BUILD_DIR/fabrica-agent"
