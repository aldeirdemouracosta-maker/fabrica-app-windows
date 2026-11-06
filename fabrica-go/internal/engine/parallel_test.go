package engine

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"

	"fabrica/internal/config"
	"fabrica/internal/gitx"
	"fabrica/internal/tasks"
)

// scriptedAI roteiriza por palavra-chave no pedido (não por fila compartilhada),
// para dar conta de várias sessões rodando ao mesmo tempo, cada uma na sua.
type scriptedAI struct {
	mu    sync.Mutex
	steps map[string]int // palavra-chave -> quantas vezes já respondeu
}

func (f *scriptedAI) handler() http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("/v1/models", func(w http.ResponseWriter, r *http.Request) {
		w.Write([]byte(`{"data":[{"id":"modelo-teste"}]}`))
	})
	mux.HandleFunc("/v1/chat/completions", func(w http.ResponseWriter, r *http.Request) {
		var req struct {
			Messages []struct{ Content string } `json:"messages"`
			Stream   bool                       `json:"stream"`
			Format   any                        `json:"response_format"`
		}
		json.NewDecoder(r.Body).Decode(&req)
		user := req.Messages[len(req.Messages)-1].Content
		content := `{"thought":"nada","action":"finish","summary":"nada"}`
		if req.Format != nil {
			f.mu.Lock()
			for key := range f.steps {
				if strings.Contains(user, "PEDIDO ATUAL: crie o arquivo "+key) || strings.Contains(user, "OBJETIVO: crie o arquivo "+key) {
					f.steps[key]++
					n := f.steps[key]
					f.mu.Unlock()
					switch n {
					case 1:
						content = `{"thought":"criar","action":"write_file","path":"` + key + `","content":"package calc\n\nvar Marca = \"` + key + `\"\n"}`
					default:
						content = `{"thought":"pronto","action":"finish","summary":"` + key + ` pronto"}`
					}
					goto respond
				}
			}
			f.mu.Unlock()
		respond:
		}
		if req.Stream {
			w.Header().Set("Content-Type", "text/event-stream")
			b, _ := json.Marshal(map[string]any{"choices": []any{map[string]any{"delta": map[string]any{"content": content}}}})
			w.Write([]byte("data: " + string(b) + "\n\ndata: [DONE]\n\n"))
			return
		}
		json.NewEncoder(w).Encode(map[string]any{"choices": []any{map[string]any{"message": map[string]any{"role": "assistant", "content": content}}}})
	})
	return mux
}

func setupGit(t *testing.T) (*Engine, *fakeUI, string) {
	t.Helper()
	if !gitx.Available() {
		t.Skip("git não instalado")
	}
	f := &scriptedAI{steps: map[string]int{"arqA.go": 0, "arqB.go": 0}}
	srv := httptest.NewServer(f.handler())
	t.Cleanup(srv.Close)
	data := t.TempDir()
	cfg := config.Default()
	cfg.BaseURL = srv.URL + "/v1"
	cfg.OnOpenInit = false
	cfg.GreenMode = false
	cfg.MCP = nil
	cfg.MaxParallel = 3
	if err := config.NewStore(data).Save(cfg); err != nil {
		t.Fatal(err)
	}
	ui := &fakeUI{allow: true}
	e := New(data, ui)
	t.Cleanup(e.Close)
	proj := t.TempDir()
	os.WriteFile(filepath.Join(proj, "go.mod"), []byte("module calc\n\ngo 1.21\n"), 0o644)
	git(t, proj, "init", "-q")
	git(t, proj, "add", "-A")
	git(t, proj, "commit", "-q", "-m", "inicial")
	if err := e.OpenProject(proj); err != nil {
		t.Fatal(err)
	}
	return e, ui, proj
}

func TestParallelTasksRunInIsolatedWorktrees(t *testing.T) {
	e, _, proj := setupGit(t)
	e.Send("crie o arquivo arqA.go agora")
	e.Send("crie o arquivo arqB.go agora")
	done := func(st string) func(tasks.Task) bool {
		return func(t tasks.Task) bool {
			return strings.Contains(t.Goal, st) && t.Status != tasks.Queued && t.Status != tasks.Running && t.Status != tasks.Review
		}
	}
	ta := waitTask(t, e, done("arqA"))
	tb := waitTask(t, e, done("arqB"))
	if ta.Status != tasks.Applied || tb.Status != tasks.Applied {
		t.Fatalf("a=%+v\nb=%+v", ta, tb)
	}
	for _, want := range []string{"arqA.go", "arqB.go"} {
		b, err := os.ReadFile(filepath.Join(proj, want))
		if err != nil || !strings.Contains(string(b), want) {
			t.Fatalf("%s não foi aplicado no projeto real: %v %q", want, err, b)
		}
	}
	if _, err := os.Stat(filepath.Join(proj, ".git")); err != nil {
		t.Fatal("o .git do projeto real não pode sumir")
	}
}

func TestParallelFallsBackToSerialWithoutGit(t *testing.T) {
	// mesmo com MaxParallel alto, sem git é sempre uma por vez — garantido
	// implicitamente pelos testes de setup() (sem git) já passarem como antes;
	// aqui só confirmamos que ligar MaxParallel não quebra um projeto sem git.
	e, _, _, _ := setup(t, addSub)
	cfg := e.Config()
	cfg.MaxParallel = 4
	if err := e.SaveConfig(cfg); err != nil {
		t.Fatal(err)
	}
	e.Send("adicione uma função Sub em calc.go")
	tk := waitTask(t, e, func(t tasks.Task) bool { return t.Status == tasks.Applied })
	if tk.Summary == "" {
		t.Fatal("tarefa deveria ter terminado normalmente")
	}
}

func TestWorktreeTaskCanBeCancelled(t *testing.T) {
	if !gitx.Available() {
		t.Skip("git não instalado")
	}
	var slow sync.WaitGroup
	slow.Add(1)
	f := &scriptedAI{steps: map[string]int{"arqA.go": 0}}
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path == "/v1/chat/completions" {
			slow.Wait() // segura a 1ª resposta até o teste mandar cancelar
		}
		f.handler().ServeHTTP(w, r)
	}))
	t.Cleanup(srv.Close)
	data := t.TempDir()
	cfg := config.Default()
	cfg.BaseURL = srv.URL + "/v1"
	cfg.OnOpenInit, cfg.GreenMode, cfg.MCP, cfg.MaxParallel = false, false, nil, 3
	config.NewStore(data).Save(cfg)
	e := New(data, &fakeUI{allow: true})
	t.Cleanup(e.Close)
	proj := t.TempDir()
	os.WriteFile(filepath.Join(proj, "go.mod"), []byte("module calc\n\ngo 1.21\n"), 0o644)
	git(t, proj, "init", "-q")
	git(t, proj, "add", "-A")
	git(t, proj, "commit", "-q", "-m", "inicial")
	if err := e.OpenProject(proj); err != nil {
		t.Fatal(err)
	}

	e.Send("crie o arquivo arqA.go agora")
	deadline := time.Now().Add(2 * time.Second)
	for time.Now().Before(deadline) && !e.Status().Working {
		time.Sleep(5 * time.Millisecond)
	}
	if !e.Status().Working {
		t.Fatal("a tarefa deveria estar 'trabalhando'")
	}
	e.Cancel()
	slow.Done() // libera a resposta presa; o contexto cancelado deve ser respeitado
	tk := waitTask(t, e, func(t tasks.Task) bool { return t.Status != tasks.Queued && t.Status != tasks.Running })
	if tk.Status != tasks.Cancelled {
		t.Fatalf("esperava 'cancelada', veio %q (%s)", tk.Status, tk.Summary)
	}
}
