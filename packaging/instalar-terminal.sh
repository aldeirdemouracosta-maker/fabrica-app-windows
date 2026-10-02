#!/bin/sh
# Instala o comando "fabrica" em ~/.local/bin (sem precisar de root).
set -e
DEST="${HOME}/.local/bin"
mkdir -p "$DEST"
cp "$(dirname "$0")/fabrica" "$DEST/fabrica"
chmod +x "$DEST/fabrica"
echo "Instalado em $DEST/fabrica"
case ":$PATH:" in
  *":$DEST:"*) ;;
  *) echo "Adicione ao PATH:  echo 'export PATH=\"\$HOME/.local/bin:\$PATH\"' >> ~/.bashrc && . ~/.bashrc" ;;
esac
echo "Pronto: entre na pasta do projeto e digite  fabrica"
