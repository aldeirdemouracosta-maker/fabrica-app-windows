#!/usr/bin/env bash
# build-appimage-linux.sh — empacota a janela nativa de Linux (Wails) já
# compilada em dois formatos:
#   1) Fabrica-Linux.tar.gz  — binário + atalho + ícone (sempre funciona)
#   2) Fabrica-x86_64.AppImage — um arquivo só, clicável (best-effort)
#
# Uso:
#   go build -tags desktop,production,webkit2_41 -o build/fabrica .
#   bash build-appimage-linux.sh build/fabrica dist
#
# O 2º argumento é a pasta de saída (padrão: dist).
set -euo pipefail

BIN="${1:-build/fabrica}"
OUT="${2:-dist}"
ICON="frontend/dist/favicon.png"

[ -f "$BIN" ] || { echo "binário não encontrado: $BIN"; exit 1; }
mkdir -p "$OUT"

# --- Monta o AppDir (estrutura padrão de AppImage) ---
APPDIR="$(mktemp -d)/AppDir"
mkdir -p "$APPDIR/usr/bin" \
         "$APPDIR/usr/share/icons/hicolor/256x256/apps" \
         "$APPDIR/usr/share/applications"
cp "$BIN" "$APPDIR/usr/bin/fabrica"
chmod +x "$APPDIR/usr/bin/fabrica"
[ -f "$ICON" ] && cp "$ICON" "$APPDIR/usr/share/icons/hicolor/256x256/apps/fabrica.png"

cat > "$APPDIR/usr/share/applications/fabrica.desktop" <<'DESK'
[Desktop Entry]
Type=Application
Name=Fabrica
Comment=Ambiente de programacao com IA local
Exec=fabrica
Icon=fabrica
Categories=Development;
Terminal=false
DESK

# --- 1) Tarball garantido (não depende de ferramenta externa) ---
TAR="$(mktemp -d)/Fabrica-Linux"
mkdir -p "$TAR"
cp "$APPDIR/usr/bin/fabrica" "$TAR/fabrica"
[ -f "$ICON" ] && cp "$ICON" "$TAR/fabrica.png"
cp "$APPDIR/usr/share/applications/fabrica.desktop" "$TAR/fabrica.desktop"
cat > "$TAR/iniciar.sh" <<'SH'
#!/usr/bin/env bash
cd "$(dirname "$0")"
exec ./fabrica "$@"
SH
chmod +x "$TAR/iniciar.sh"
cat > "$TAR/LEIA-ME.txt" <<'TXT'
Fábrica — janela nativa de Linux
================================
Rode:  ./iniciar.sh   (ou dê dois cliques em "fabrica")

Precisa das bibliotecas GTK3 e WebKit2GTK 4.1 no sistema:
  Ubuntu/Debian: sudo apt install libgtk-3-0 libwebkit2gtk-4.1-0
  Fedora:        sudo dnf install gtk3 webkit2gtk4.1
  Arch:          sudo pacman -S gtk3 webkit2gtk-4.1

Se preferir não instalar nada, use a versão pelo navegador
(pacote Fabrica-Linux-grafico, com fabrica-web).
TXT
( cd "$(dirname "$TAR")" && tar czf "$OLDPWD/$OUT/Fabrica-Linux.tar.gz" "$(basename "$TAR")" )
echo "✓ tarball: $OUT/Fabrica-Linux.tar.gz"

# --- 2) AppImage (best-effort; não derruba o job se faltar ferramenta) ---
export APPIMAGE_EXTRACT_AND_RUN=1 DEPLOY_GTK_VERSION=3 OUTPUT="Fabrica-x86_64.AppImage"
TOOLS="$(mktemp -d)"
dl() { curl -fsSL --retry 3 -o "$1" "$2"; }
BASE="https://github.com"
if dl "$TOOLS/linuxdeploy" "$BASE/linuxdeploy/linuxdeploy/releases/download/continuous/linuxdeploy-x86_64.AppImage" \
   && dl "$TOOLS/gtk.sh" "https://raw.githubusercontent.com/linuxdeploy/linuxdeploy-plugin-gtk/master/linuxdeploy-plugin-gtk.sh"; then
  chmod +x "$TOOLS/linuxdeploy" "$TOOLS/gtk.sh"
  cp "$TOOLS/gtk.sh" "$TOOLS/linuxdeploy-plugin-gtk.sh"
  if ( cd "$TOOLS" && ./linuxdeploy --appdir "$APPDIR" \
        --desktop-file "$APPDIR/usr/share/applications/fabrica.desktop" \
        --icon-file "$APPDIR/usr/share/icons/hicolor/256x256/apps/fabrica.png" \
        --plugin gtk --output appimage ); then
    mv "$TOOLS"/*.AppImage "$OUT/Fabrica-x86_64.AppImage" 2>/dev/null \
      && echo "✓ AppImage: $OUT/Fabrica-x86_64.AppImage" \
      || echo "AppImage não gerado (sem arquivo de saída) — tarball basta"
  else
    echo "linuxdeploy falhou — seguindo só com o tarball"
  fi
else
  echo "não consegui baixar as ferramentas de AppImage — seguindo só com o tarball"
fi

echo "pronto."
