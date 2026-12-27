#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
root=$PWD
work="${FABRICA_BUILD_DIR:-$HOME/.local/share/fabrica-rattle-preview}"
export PATH="$HOME/.local/bin:$PATH"
rev=3237c1496bb7566637d2bacf51c67d8c984d4e56
src="$work/anthropics-$rev"
bin="$work/fabrica-agent"
free -h
df -h "$HOME"
awk '/^MemTotal:/ && $2 < 31457280 {print "Aviso: menos de 30 GiB de RAM. O bootstrap pede 32 GiB. Swap pode ajudar, sem garantia."}' /proc/meminfo
[[ $(uname -m) == x86_64 ]] && grep -qw avx2 /proc/cpuinfo || { echo "Requer x86-64 e AVX2"; exit 1; }
case "${1:-check}" in
check) exit 0 ;;
build|iniciar) ;;
*) echo "Use check, build ou iniciar"; exit 2 ;;
esac
mkdir -p "$work"
if [[ $1 == iniciar && ! -x "$bin" ]]; then
    echo "No Ubuntu, execute bash rattle/linux.sh build primeiro. Veja LEIA-ME.txt."
    exit 1
fi
if [[ ! -x "$work/venv/bin/python" ]]; then python3 -m venv "$work/venv"; fi
py="$work/venv/bin/python"
if [[ $1 == build ]]; then
    for tool in git gcc bazel rustup; do
        command -v "$tool" >/dev/null || { echo "Instale $tool antes de compilar."; exit 1; }
    done
    "$py" -m pip install -r requirements.txt
    if [[ ! -d "$src/.git" ]]; then
        git clone --no-checkout https://github.com/anthropics/rattle.git "$src"
    fi
    git -C "$src" checkout --detach "$rev"
    tmp=$(mktemp -d "$work/build.XXXXXX")
    trap 'rm -rf -- "$tmp"' EXIT
    cp "$root/rattle/src/main.rt" "$tmp/main.rt"
    (
        cd "$src/rattle"
        if [[ ! -f "$work/$rev.ready" || ! -x build/rattle ]]; then
            (cd ../antt && rustup target add x86_64-unknown-linux-musl)
            ./bootstrap.sh
            touch "$work/$rev.ready"
        fi
        bazel build --jobs=2 --output_groups=code //library/{core,os,access,heap,global,alloc,std}
        libs=()
        for c in core os access heap global alloc std; do libs+=("$c=bazel-bin/library/$c/$c.rti"); done
        build/rattle build --unproved --crate-name fabrica --output "$tmp/agent" \
            --library-crates core,os,access,heap,global,alloc,std "${libs[@]}" \
            "fabrica=$tmp/main.rt,core,std"
    )
    QT_QPA_PLATFORM=offscreen FABRICA_RATTLE="$tmp/agent" "$py" -m pytest -q
    test -x "$tmp/agent"
    mv "$tmp/agent" "$bin"
    echo "Compilado e testado. Inicie com bash rattle/linux.sh iniciar"
    exit 0
fi
export FABRICA_RATTLE="$bin" FABRICA_HOME="$work/perfil"
"$py" -c 'from app.agent.rattle_policy import decide; decide(9, green_mode=True)'
exec "$py" run.py
