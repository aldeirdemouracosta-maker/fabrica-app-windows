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

echo "-- baixando gramáticas tree-sitter (mapa do código do agente; só nesta instalação)"
"$VENV/bin/python" - <<'PY' || echo "   (não foi possível baixar agora; o mapa usa um modo simples)"
from tree_sitter_language_pack import download
download(["python", "javascript", "typescript", "tsx", "rust", "go", "java", "c", "cpp",
          "csharp", "ruby", "php", "kotlin"])
PY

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

# Bibliotecas do sistema que o Qt precisa para abrir janelas (não instala nada sozinho).
# Num Ubuntu sem ambiente gráfico (ex.: WSL) várias costumam faltar.
declare -A PKG=(
  [libxcb-cursor.so.0]=libxcb-cursor0 [libxcb-icccm.so.4]=libxcb-icccm4
  [libxcb-image.so.0]=libxcb-image0 [libxcb-keysyms.so.1]=libxcb-keysyms1
  [libxcb-render-util.so.0]=libxcb-render-util0 [libxcb-util.so.1]=libxcb-util1
  [libxcb-xkb.so.1]=libxcb-xkb1 [libxkbcommon-x11.so.0]=libxkbcommon-x11-0
  [libxkbcommon.so.0]=libxkbcommon0 [libEGL.so.1]=libegl1 [libGL.so.1]=libgl1
  [libOpenGL.so.0]=libopengl0 [libfontconfig.so.1]=libfontconfig1
  [libfreetype.so.6]=libfreetype6 [libdbus-1.so.3]=libdbus-1-3
  [libX11-xcb.so.1]=libx11-xcb1 [libX11.so.6]=libx11-6 [libxcb.so.1]=libxcb1
  [libxcb-shape.so.0]=libxcb-shape0 [libxcb-randr.so.0]=libxcb-randr0
  [libxcb-xfixes.so.0]=libxcb-xfixes0 [libxcb-sync.so.1]=libxcb-sync1
  [libxcb-shm.so.0]=libxcb-shm0 [libxcb-render.so.0]=libxcb-render0
  [libxcb-glx.so.0]=libxcb-glx0 [libxcb-xinput.so.0]=libxcb-xinput0
  [libSM.so.6]=libsm6 [libICE.so.6]=libice6
)
QT_DIR="$("$VENV/bin/python" -c 'import PySide6, os; print(os.path.join(os.path.dirname(PySide6.__file__), "Qt"))')"
missing_libs=$(ldd "$QT_DIR/plugins/platforms/libqxcb.so" "$QT_DIR"/lib/libQt6{XcbQpa,Gui,Widgets,Core,DBus}.so.6 2>/dev/null \
  | awk '/not found/ {print $1}' | sort -u)
required=() unknown=()
for lib in $missing_libs; do
  if [ -n "${PKG[$lib]:-}" ]; then required+=("${PKG[$lib]}"); else unknown+=("$lib"); fi
done
if [ ${#required[@]} -gt 0 ] || [ ${#unknown[@]} -gt 0 ]; then
  echo
  echo "!! OBRIGATÓRIO: faltam bibliotecas para o Fábrica abrir a janela."
  [ ${#required[@]} -gt 0 ] && echo "   sudo apt install $(printf '%s\n' "${required[@]}" | sort -u | tr '\n' ' ')"
  [ ${#unknown[@]} -gt 0 ] && echo "   Outras bibliotecas ausentes (procure o pacote): ${unknown[*]}"
fi
command -v bwrap >/dev/null || { echo; echo "Recomendado (bloqueio de rede nos testes): sudo apt install bubblewrap"; }
if command -v bwrap >/dev/null && ! bwrap --ro-bind / / --unshare-net true 2>/dev/null \
   && [ "$(cat /proc/sys/kernel/apparmor_restrict_unprivileged_userns 2>/dev/null)" = "1" ]; then
  echo
  echo "Recomendado: o AppArmor do Ubuntu bloqueia o bubblewrap (testes rodam sem bloqueio de rede)."
  echo "Para liberar só o bubblewrap, rode:"
  echo
  (cd "$REPO" && "$VENV/bin/python" -c 'from app.sandbox.network import apparmor_fix_command; print(apparmor_fix_command())') \
    2>/dev/null | sed 's/^/   /'
fi
if grep -qi microsoft /proc/version 2>/dev/null; then
  echo
  echo "WSL detectado: as janelas aparecem via WSLg (Windows 11 ou Windows 10 com WSL atualizado: wsl --update)."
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
