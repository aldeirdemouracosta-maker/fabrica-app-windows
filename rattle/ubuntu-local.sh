#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
root=$PWD
. /etc/os-release
echo "Sistema: $PRETTY_NAME"
echo "Origem: $root"
echo "Volume do projeto e volume Linux:"
df -h "$root" "$HOME"
free -h
swapon --show || true
if [[ "$ID" != ubuntu ]]; then
    echo "Selecione Ubuntu com o nome listado por wsl.exe -l -v."
    exit 2
fi
mode=${1:-teste}
case "$mode" in
    diagnostico) bash rattle/linux.sh check; exit 0 ;;
    teste|compilar) ;;
    *) echo 'Use diagnostico, teste ou compilar'; exit 2 ;;
esac
work="$HOME/.local/share/fabrica-rattle-preview"
mkdir -p "$work"
run=$(mktemp -d "$work/ubuntu.XXXXXXXX")
trap 'rm -rf -- "$run"' EXIT
# Copiar somente o programa e os testes. Não importar sessões nem ambiente Windows.
tar --exclude='__pycache__' --exclude='.pytest_cache' --exclude='*.pyc' -cf - app tests rattle packaging knowledge docs requirements.txt run.py AGENTS.md README.md | tar -xf - -C "$run"
if [[ -f run_cli.py ]]; then cp run_cli.py "$run/"; fi
cd "$run"
unset FABRICA_RATTLE
export FABRICA_HOME="$run/perfil" QT_QPA_PLATFORM=offscreen PYTHONUTF8=1
if [[ "$mode" == compilar ]]; then
    echo "Compilação experimental, a swap não equivale à RAM."
    export CARGO_BUILD_JOBS=2
    bash rattle/linux.sh build
    exit 0
fi
if [[ ! -x "$work/venv/bin/python" ]]; then
    python3 -m venv "$work/venv" || { echo "Instale python3-venv no Ubuntu."; exit 3; }
fi
export PATH="$work/venv/bin:$PATH"
python -m pip install --disable-pip-version-check -r requirements.txt
python -m pytest -q
prints=$(mktemp -d "$root/prints-ubuntu.XXXXXXXX")
echo "Capturas em $prints"
if command -v xvfb-run >/dev/null; then
    QT_QPA_PLATFORM=xcb xvfb-run -a -s '-screen 0 1920x1080x24' python -m pytest -s -q tests/test_ubuntu_desktop.py
    QT_QPA_PLATFORM=xcb xvfb-run -a -s '-screen 0 1920x1080x24' python rattle/capturas.py "$prints"
else
    python rattle/capturas.py "$prints"
    echo 'Xvfb indisponível. Interface testada apenas no modo offscreen.'
fi
python rattle/paridade.py
echo "Testes de compatibilidade concluídos. A compilação nativa é separada."
