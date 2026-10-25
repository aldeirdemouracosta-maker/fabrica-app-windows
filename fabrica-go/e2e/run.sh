#!/usr/bin/env bash
# Roda o robô de teste da tela: IA falsa + fabrica-web + navegador.
set -euo pipefail
cd "$(dirname "$0")/.."
work=$(mktemp -d)
shots=${SHOTS:-$work/prints}
mkdir -p "$work/proj" "$shots"
cat > "$work/proj/go.mod" <<'GO'
module calc

go 1.21
GO
printf 'package calc\n\nfunc Add(a, b int) int { return a + b }\n' > "$work/proj/calc.go"
printf 'package calc\n\nimport "testing"\n\nfunc TestAdd(t *testing.T) {\n\tif Add(2, 2) != 4 {\n\t\tt.Fatal("errado")\n\t}\n}\n' > "$work/proj/calc_test.go"

mkdir -p "$work/zipsrc/tatu-zip" && printf 'print("tatu")\n' > "$work/zipsrc/tatu-zip/jogo.py"
(cd "$work/zipsrc" && python3 -c "import shutil; shutil.make_archive('../tatu-zip', 'zip', '.')")
export E2E_ZIP="$work/tatu-zip.zip"
mkdir -p "$work/skillsrc/minha-skill"
printf -- '---\nname: minha-skill\ndescription: Skill de teste do robô.\n---\n# Minha skill\nFaça X.\n' > "$work/skillsrc/minha-skill/SKILL.md"
export E2E_SKILL="$work/skillsrc"
go build -o "$work/fakeai" ./e2e/fakeai
go build -o "$work/fabrica-web" ./cmd/fabrica-web
"$work/fakeai" -addr 127.0.0.1:18080 & ai=$!
mkdir -p "$work/dados" && printf '{"projects_dir": "%s"}' "$work/projetos" > "$work/dados/config.json"
FABRICA_HOME="$work/dados" "$work/fabrica-web" -addr 127.0.0.1:18765 & web=$!
trap 'kill $ai $web 2>/dev/null || true' EXIT
for _ in $(seq 50); do curl -fs http://127.0.0.1:18765/ >/dev/null && break; sleep 0.2; done
node e2e/e2e.cjs http://127.0.0.1:18765/ "$work/proj" "$shots"
echo "prints: $shots"
