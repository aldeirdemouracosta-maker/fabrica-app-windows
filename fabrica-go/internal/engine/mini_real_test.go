package engine

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"sync/atomic"
	"testing"

	"fabrica/internal/tasks"
)

// TestRealMiniSWEAgentFixesBug roda o mini-SWE-agent DE VERDADE (pip install
// mini-swe-agent) dirigido pelo motor do Fábrica, contra um servidor de IA
// falso que responde no formato dele. Prova a cadeia inteira: descoberta do
// modelo "auto", argumentos, variáveis de ambiente (sem o assistente do 1º uso),
// edição no projeto, testes (gates) e revisão. Ligado por FABRICA_REAL_MINI=1;
// FABRICA_MINI_BIN é a pasta onde está o "mini", se não estiver no PATH.
func TestRealMiniSWEAgentFixesBug(t *testing.T) {
	if os.Getenv("FABRICA_REAL_MINI") == "" {
		t.Skip("defina FABRICA_REAL_MINI=1 (e pip install mini-swe-agent) para rodar")
	}
	if dir := os.Getenv("FABRICA_MINI_BIN"); dir != "" {
		t.Setenv("PATH", dir+string(os.PathListSeparator)+os.Getenv("PATH"))
	}
	replies := []string{
		"THOUGHT: Add está subtraindo; troco por soma.\n\n```mswea_bash_command\nsed -i 's/a - b/a + b/' calc.go && cat calc.go\n```",
		"THOUGHT: corrigido, finalizo.\n\n```mswea_bash_command\necho COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT\n```",
	}
	var calls atomic.Int32
	mux := http.NewServeMux()
	mux.HandleFunc("/v1/models", func(w http.ResponseWriter, r *http.Request) {
		json.NewEncoder(w).Encode(map[string]any{"data": []map[string]any{{"id": "fake-coder"}}})
	})
	mux.HandleFunc("/v1/chat/completions", func(w http.ResponseWriter, r *http.Request) {
		var body struct {
			Model string `json:"model"`
		}
		json.NewDecoder(r.Body).Decode(&body)
		if body.Model != "fake-coder" { // o motor tem que descobrir e repassar o modelo
			t.Errorf("modelo recebido = %q, esperado fake-coder", body.Model)
		}
		i := int(calls.Add(1)) - 1
		if i >= len(replies) {
			i = len(replies) - 1
		}
		json.NewEncoder(w).Encode(map[string]any{
			"id": "x", "object": "chat.completion", "model": body.Model,
			"choices": []map[string]any{{"index": 0, "finish_reason": "stop",
				"message": map[string]any{"role": "assistant", "content": replies[i]}}},
			"usage": map[string]any{"prompt_tokens": 10, "completion_tokens": 10, "total_tokens": 20},
		})
	})
	srv := httptest.NewServer(mux)
	defer srv.Close()

	e, _, _, proj := setup(t, nil)
	// o projeto começa com um bug: Add subtrai
	os.WriteFile(filepath.Join(proj, "calc.go"), []byte("package calc\n\nfunc Add(a, b int) int { return a - b }\n"), 0o644)
	cfg := e.Config()
	cfg.Engine, cfg.Model, cfg.BaseURL = "miniswe", "auto", srv.URL+"/v1"
	if err := e.SaveConfig(cfg); err != nil {
		t.Fatal(err)
	}
	e.Send("o teste TestAdd falha; corrija o bug em calc.go")
	tk := waitTask(t, e, func(t tasks.Task) bool { return t.Status == tasks.Applied || t.Status == tasks.Failed })
	if tk.Status != tasks.Applied {
		t.Fatalf("status=%s resumo=%q passos=%+v", tk.Status, tk.Summary, tk.Steps)
	}
	b, _ := os.ReadFile(filepath.Join(proj, "calc.go"))
	if !strings.Contains(string(b), "a + b") {
		t.Fatalf("o bug não foi corrigido:\n%s", b)
	}
	if tk.Gates != "verdes" {
		t.Fatalf("depois da correção os testes deviam passar; gates=%s", tk.Gates)
	}
	if calls.Load() < 2 {
		t.Fatalf("o mini deveria ter chamado o modelo ao menos 2 vezes, chamou %d", calls.Load())
	}
}
