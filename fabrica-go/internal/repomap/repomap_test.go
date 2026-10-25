package repomap

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestBuildRanksUsedFilesFirst(t *testing.T) {
	dir := t.TempDir()
	files := map[string]string{
		"jogo.py":        "from tatu import Tatu\nfrom mapa import Mapa\nclass Jogo:\n    def passo(self):\n        Tatu().cavar()\n",
		"tatu.py":        "class Tatu:\n    def cavar(self):\n        pass\n    def andar(self, dx):\n        pass\n",
		"mapa.py":        "class Mapa:\n    pass\n",
		"sobra.py":       "def nunca_usada():\n    pass\n",
		"web/app.ts":     "export function iniciar() {}\nexport const somar = (a, b) => a + b\nexport class Painel {}\n",
		"src/main.go":    "package main\n\ntype Servidor struct{}\n\nfunc (s *Servidor) Rodar() {}\nfunc main() {}\n",
		"README.md":      "# leia",
		"node_modules/x": "ignorar",
	}
	for name, body := range files {
		p := filepath.Join(dir, name)
		os.MkdirAll(filepath.Dir(p), 0o755)
		os.WriteFile(p, []byte(body), 0o644)
	}
	m := Build(dir, 4000)
	for _, want := range []string{"tatu.py: Tatu, cavar, andar", "web/app.ts: iniciar, somar, Painel", "src/main.go: Servidor, Rodar, main", "README.md"} {
		if !strings.Contains(m, want) {
			t.Errorf("faltou %q em:\n%s", want, m)
		}
	}
	if strings.Contains(m, "node_modules") {
		t.Error("node_modules deveria ser ignorado")
	}
	if strings.Index(m, "tatu.py") > strings.Index(m, "sobra.py") {
		t.Errorf("arquivo usado por outros deveria vir antes:\n%s", m)
	}
	if small := Build(dir, 60); !strings.Contains(small, "[… mais") {
		t.Errorf("orçamento não respeitado:\n%s", small)
	}
}
