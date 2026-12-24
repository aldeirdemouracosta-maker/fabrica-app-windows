package engine

import (
	"os"
	"path/filepath"
	"strings"
	"testing"

	"fabrica/internal/tasks"
)

// Teste de tela de verdade num jogo pygame: o agente escreve tests/test_tela.py,
// os gates rodam o pytest sem janela e o resultado é aplicado.
// Só roda com FABRICA_UI_VENV apontando um venv com pytest e pygame.
func TestRealPygameScreenTest(t *testing.T) {
	venv := os.Getenv("FABRICA_UI_VENV")
	if venv == "" {
		t.Skip("defina FABRICA_UI_VENV (venv com pytest e pygame)")
	}
	jogo, _ := os.ReadFile(filepath.Join("testdata", "jogo.py"))
	modelo, _ := os.ReadFile(filepath.Join("..", "uitest", "modelo_pygame.py"))
	e, _, _, proj := setup(t, []map[string]any{
		{"thought": "ler", "action": "read_file", "path": "jogo.py"},
		{"thought": "escrever teste", "action": "write_file", "path": "tests/test_tela.py", "content": string(modelo)},
		{"thought": "rodar", "action": "run_gates"},
		{"thought": "pronto", "action": "finish", "summary": "3 testes de tela do jogo"},
	})
	os.Remove(filepath.Join(proj, "go.mod")) // só o jogo, sem o projeto Go do setup
	os.Remove(filepath.Join(proj, "calc.go"))
	os.Remove(filepath.Join(proj, "calc_test.go"))
	os.WriteFile(filepath.Join(proj, "jogo.py"), jogo, 0o644)
	if err := os.Symlink(venv, filepath.Join(proj, ".venv")); err != nil {
		t.Fatal(err)
	}
	if _, err := e.Send("crie testes de tela para o jogo"); err != nil {
		t.Fatal(err)
	}
	// Review is also published during automatic application. Wait for completion.
	tk := waitTask(t, e, func(t tasks.Task) bool {
		return t.Status != tasks.Queued && t.Status != tasks.Running && !e.Status().Working
	})
	if tk.Status != tasks.Applied || tk.Gates != "verdes" {
		t.Fatalf("status %s, testes %s: %s\n%s", tk.Status, tk.Gates, tk.Summary, strings.Join(tk.Log, "\n"))
	}
	if b, err := os.ReadFile(filepath.Join(proj, "tests", "test_tela.py")); err != nil || !strings.Contains(string(b), "K_RIGHT") {
		t.Fatal("teste de tela não foi gravado no projeto")
	}
}
