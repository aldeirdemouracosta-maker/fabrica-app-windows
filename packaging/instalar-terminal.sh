#!/bin/sh
# Instala o comando "fabrica" para o seu usuário (sem root):
#   programa em ~/.local/share/fabrica-terminal  e  atalho em ~/.local/bin/fabrica
set -e
ORIGEM="$(cd "$(dirname "$0")" && pwd)/programa"
PASTA="${HOME}/.local/share/fabrica-terminal"
BIN="${HOME}/.local/bin"

if [ ! -x "$ORIGEM/fabrica" ]; then
  echo "Não achei $ORIGEM/fabrica. Rode este script de dentro da pasta descompactada." >&2
  exit 1
fi
mkdir -p "$BIN" "$(dirname "$PASTA")"
# remove a versão anterior (inclusive o binário único das versões até a 3.4.2) antes de copiar:
# sobrescrever um executável em uso pode corrompê-lo
rm -rf "$PASTA" "$BIN/fabrica"
cp -r "$ORIGEM" "$PASTA"
ln -s "$PASTA/fabrica" "$BIN/fabrica"
# restos de execuções antigas do binário único
rm -rf /tmp/_MEI* 2>/dev/null || true

echo "Instalado: $("$BIN/fabrica" --versao)"
case ":$PATH:" in
  *":$BIN:"*) ;;
  *) echo "Adicione ao PATH:  echo 'export PATH=\"\$HOME/.local/bin:\$PATH\"' >> ~/.bashrc && . ~/.bashrc" ;;
esac
echo "Pronto: entre na pasta do projeto e digite  fabrica"
