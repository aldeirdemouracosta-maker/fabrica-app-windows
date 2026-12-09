#!/usr/bin/env bash
# setup-linux.sh — prepara a "oficina Linux" do Fábrica.
# Instala só o que falta: navegador, Python+dogtail+AT-SPI (robô de desktop) e
# Playwright (robô de tela). É seguro rodar várias vezes. Não mexe em GPU/CUDA.
#
#   bash setup-linux.sh            # instala o que falta
#   bash setup-linux.sh --check    # só mostra o que tem/falta, não instala
set -u

say()  { printf '\033[1;36m==>\033[0m %s\n' "$*"; }
ok()   { printf '  \033[1;32m✓\033[0m %s\n' "$*"; }
miss() { printf '  \033[1;33m•\033[0m %s\n' "$*"; }
have() { command -v "$1" >/dev/null 2>&1; }

CHECK_ONLY=0
[ "${1:-}" = "--check" ] && CHECK_ONLY=1

# Descobre o gerenciador de pacotes (apt, dnf, pacman, zypper).
PKG=""; INSTALL=""
if   have apt-get; then PKG=apt;    INSTALL="sudo apt-get install -y"
elif have dnf;     then PKG=dnf;    INSTALL="sudo dnf install -y"
elif have pacman;  then PKG=pacman; INSTALL="sudo pacman -S --noconfirm"
elif have zypper;  then PKG=zypper; INSTALL="sudo zypper install -y"
fi
say "Gerenciador de pacotes: ${PKG:-nenhum detectado}"

pkg() { # pkg <apt> <dnf> <pacman> <zypper>
  case "$PKG" in
    apt) echo "$1";; dnf) echo "$2";; pacman) echo "$3";; zypper) echo "$4";;
  esac
}

install_pkgs() {
  [ -z "$PKG" ] && { miss "sem gerenciador de pacotes conhecido — instale manualmente: $*"; return 1; }
  [ "$CHECK_ONLY" = 1 ] && { miss "instalaria: $*"; return 0; }
  say "instalando: $*"
  $INSTALL "$@"
}

# 1) Navegador + xdg-open (abrir a tela)
say "Básico (navegador)"
if have xdg-open || have sensible-browser; then ok "abrir navegador"; else
  install_pkgs "$(pkg xdg-utils xdg-utils xdg-utils xdg-utils)"; fi
if have firefox || have chromium || have chromium-browser || have google-chrome; then ok "navegador"; else
  install_pkgs "$(pkg firefox firefox firefox firefox)"; fi

# 2) Python (robô de desktop)
say "Python 3"
if have python3; then ok "python3 ($(python3 --version 2>&1))"; else
  install_pkgs "$(pkg python3 python3 python python3)" "$(pkg python3-pip python3-pip python-pip python3-pip)"; fi

PIP="python3 -m pip"
$PIP --version >/dev/null 2>&1 || install_pkgs "$(pkg python3-pip python3-pip python-pip python3-pip)"

# 3) AT-SPI (a ponte de acessibilidade que o dogtail usa)
say "AT-SPI (acessibilidade)"
if python3 -c "import pyatspi" >/dev/null 2>&1; then ok "pyatspi"; else
  install_pkgs \
    "$(pkg python3-pyatspi python3-pyatspi python-atspi python3-atspi)" \
    "$(pkg at-spi2-core at-spi2-core at-spi2-core at-spi2-core)"; fi

# 4) dogtail (o driver do robô de desktop Linux)
say "dogtail (robô de desktop)"
if python3 -c "import dogtail" >/dev/null 2>&1; then ok "dogtail"; else
  if [ "$CHECK_ONLY" = 1 ]; then miss "instalaria: pip install dogtail"; else
    say "pip install dogtail"
    $PIP install --user dogtail || $PIP install --user --break-system-packages dogtail || \
      miss "não consegui instalar dogtail via pip (tente: pipx install dogtail)"
  fi
fi

# 5) Ligar a acessibilidade (GNOME) — sem isso o dogtail não enxerga as janelas
if have gsettings; then
  if [ "$CHECK_ONLY" = 1 ]; then miss "ligaria: toolkit-accessibility true"; else
    gsettings set org.gnome.desktop.interface toolkit-accessibility true 2>/dev/null \
      && ok "acessibilidade ligada" || miss "não deu para ligar acessibilidade (faça no painel do sistema)"
  fi
fi

# 6) Playwright (robô de tela / web)
say "Playwright (robô de tela)"
if have node && have npm; then ok "node ($(node --version))"; else
  install_pkgs "$(pkg nodejs nodejs nodejs nodejs)" "$(pkg npm npm npm npm)"; fi
if have npx; then
  if [ "$CHECK_ONLY" = 1 ]; then miss "instalaria: playwright + chromium"; else
    say "npm install playwright + chromium"
    npm install -g playwright >/dev/null 2>&1 || miss "falhou npm -g playwright (tente com sudo)"
    npx --yes playwright install --with-deps chromium || miss "falhou o download do chromium do Playwright"
  fi
fi

echo
say "Pronto. Abra o Fábrica → Config → 'Checar ambiente' para confirmar."
say "GPU/CUDA (P100) e Vulkan (RX 580) são à parte — instale os drivers da sua distro."
