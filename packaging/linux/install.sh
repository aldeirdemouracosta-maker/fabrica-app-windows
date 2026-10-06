#!/usr/bin/env bash
# Instala o Fábrica para o usuário atual (Ubuntu/Debian), a partir deste repositório.
# - cria um ambiente Python em <repo>/.venv com as dependências;
# - cria o comando ~/.local/bin/fabrica;
# - cria o atalho no menu de aplicativos (~/.local/share/applications/fabrica.desktop).
# Não usa sudo. Pacotes do sistema que faltarem são apenas indicados.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
VENV="$REPO/.venv"
BIN_DIR="${HOME}/.local/bin"
APP_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"

echo "== Fábrica: instalação em $REPO"

if ! command -v python3 >/dev/null; then
  echo "ERRO: python3 não encontrado. Instale com: sudo apt install python3 python3-venv" >&2
  exit 1
fi
if ! python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)'; then
  echo "ERRO: é preciso Python 3.10 ou mais novo (encontrado: $(python3 --version))." >&2
  exit 1
fi

if [ ! -x "$VENV/bin/python" ]; then
  echo "-- criando ambiente Python em $VENV"
  if ! python3 -m venv "$VENV"; then
    echo "ERRO: falta o módulo venv. Instale com: sudo apt install python3-venv" >&2
    exit 1
  fi
fi
echo "-- instalando dependências (requirements.txt)"
"$VENV/bin/python" -m pip install --quiet --upgrade pip
"$VENV/bin/python" -m pip install --quiet -r "$REPO/requirements.txt"

mkdir -p "$BIN_DIR" "$APP_DIR"
cat > "$BIN_DIR/fabrica" <<LAUNCHER
#!/usr/bin/env bash
# Inicia o Fábrica. Uso: fabrica [pasta-do-projeto]
exec "$VENV/bin/python" "$REPO/run.py" "\$@"
LAUNCHER
chmod +x "$BIN_DIR/fabrica"
echo "-- comando criado: $BIN_DIR/fabrica"

cat > "$APP_DIR/fabrica.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Fábrica
Comment=Agente de programação com IA local
Exec=$BIN_DIR/fabrica %f
Icon=applications-development
Terminal=false
Categories=Development;IDE;
DESKTOP
echo "-- atalho criado: $APP_DIR/fabrica.desktop"

# Avisos sobre pacotes do sistema (não instala nada sozinho).
missing=()
if command -v ldconfig >/dev/null && ! ldconfig -p | grep -q "libxcb-cursor.so.0"; then
  missing+=("libxcb-cursor0")   # exigido pelo Qt 6 para abrir janelas no X11
fi
command -v bwrap >/dev/null || missing+=("bubblewrap")  # bloqueio de rede nos gates
if [ ${#missing[@]} -gt 0 ]; then
  echo
  echo "Recomendado instalar: sudo apt install ${missing[*]}"
fi
case ":$PATH:" in
  *":$BIN_DIR:"*) ;;
  *) echo "Aviso: $BIN_DIR não está no PATH; abra um novo terminal ou use $BIN_DIR/fabrica." ;;
esac

if ! command -v llama-server >/dev/null; then
  echo
  echo "IA local: instale o llama.cpp (build Vulkan) e inicie, por exemplo:"
  echo "  llama-server -m modelo.gguf -ngl 99 -c 16384 --jinja --port 8080"
fi
echo
echo "Pronto. Abra pelo menu de aplicativos (Fábrica) ou rode: fabrica"
