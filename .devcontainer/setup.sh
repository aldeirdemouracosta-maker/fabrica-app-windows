#!/usr/bin/env bash
set -euo pipefail
sudo apt-get update
sudo apt-get install -y build-essential git python3-venv pkg-config libssl-dev libegl1 libgl1 libxkbcommon-x11-0 libdbus-1-3 libxcb-cursor0 unzip zip
mkdir -p "$HOME/.local/bin"
GOBIN="$HOME/.local/bin" go install github.com/bazelbuild/bazelisk@v1.26.0
ln -sf bazelisk "$HOME/.local/bin/bazel"
bash rattle/linux.sh check
