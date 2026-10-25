package engine

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/modelcontextprotocol/go-sdk/mcp"

	"fabrica/internal/config"
	"fabrica/internal/tasks"
)

// fakeAI responde /models e /chat/completions com ações roteirizadas.
type fakeAI struct {
	mu      sync.Mutex
	actions []map[string]any
	prompts []string
}

func (f *fakeAI) handler() http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("/v1/models", func(w http.ResponseWriter, r *http.Request) {
		w.Write([]byte(`{"data":[{"id":"modelo-teste"}]}`))
	})
	mux.HandleFunc("/v1/chat/completions", func(w http.ResponseWriter, r *http.Request) {
		var req struct {
			Messages []struct{ Content string } `json:"messages"`
			Stream   bool                       `json:"stream"`
		}
		json.NewDecoder(r.Body).Decode(&req)
		f.mu.Lock()
		f.prompts = append(f.prompts, req.Messages[len(req.Messages)-1].Content)
		var content string
		if req.Stream {
			content = "Olá! Sou o assistente."
		} else if len(f.actions) > 0 {
			b, _ := json.Marshal(f.actions[0])
			if len(f.actions) > 1 {
				f.actions = f.actions[1:]
			}
			content = string(b)
		}
		f.mu.Unlock()
		if req.Stream {
			w.Header().Set("Content-Type", "text/event-stream")
			for _, p := range []string{"Olá! ", "Sou o assistente."} {
				b, _ := json.Marshal(map[string]any{"choices": []any{map[string]any{"delta": map[string]any{"content": p}}}})
				w.Write([]byte("data: " + string(b) + "\n\n"))
			}
			w.Write([]byte("data: [DONE]\n\n"))
			return
		}
		json.NewEncoder(w).Encode(map[string]any{"choices": []any{map[string]any{"message": map[string]any{"role": "assistant", "content": content}}}})
	})
	return mux
}

type fakeUI struct {
	mu     sync.Mutex
	events []string
	allow  bool
	asked  []string
	chat   strings.Builder
}

func (u *fakeUI) Emit(ev string, data any) {
	u.mu.Lock()
	defer u.mu.Unlock()
	u.events = append(u.events, ev)
	if ev == "chat" {
		u.chat.WriteString(data.(string))
	}
}

func (u *fakeUI) Confirm(title, msg string) bool {
	u.mu.Lock()
	defer u.mu.Unlock()
	u.asked = append(u.asked, msg)
	return u.allow
}

func setup(t *testing.T, actions []map[string]any) (*Engine, *fakeAI, *fakeUI, string) {
	t.Helper()
	f := &fakeAI{actions: actions}
	srv := httptest.NewServer(f.handler())
	t.Cleanup(srv.Close)
	data := t.TempDir()
	cfg := config.Default()
	cfg.BaseURL = srv.URL + "/v1"
	cfg.OnOpenInit = false
	cfg.GreenMode = false
	cfg.MCP = nil
	if err := config.NewStore(data).Save(cfg); err != nil {
		t.Fatal(err)
	}
	ui := &fakeUI{allow: true}
	e := New(data, ui)
	t.Cleanup(e.Close)
	proj := t.TempDir()
	os.WriteFile(filepath.Join(proj, "calc.go"), []byte("package calc\n\nfunc Add(a, b int) int { return a + b }\n"), 0o644)
	os.WriteFile(filepath.Join(proj, "go.mod"), []byte("module calc\n\ngo 1.21\n"), 0o644)
	os.WriteFile(filepath.Join(proj, "calc_test.go"), []byte("package calc\n\nimport \"testing\"\n\nfunc TestAdd(t *testing.T) {\n\tif Add(2, 2) != 4 {\n\t\tt.Fatal(\"errado\")\n\t}\n}\n"), 0o644)
	if err := e.OpenProject(proj); err != nil {
		t.Fatal(err)
	}
	return e, f, ui, proj
}

func waitTask(t *testing.T, e *Engine, done func(tasks.Task) bool) tasks.Task {
	t.Helper()
	deadline := time.Now().Add(60 * time.Second)
	for time.Now().Before(deadline) {
		for _, tk := range e.Tasks.List(e.Project()) {
			if done(tk) {
				return tk
			}
		}
		time.Sleep(20 * time.Millisecond)
	}
	t.Fatalf("tarefa não terminou: %+v", e.Tasks.List(e.Project()))
	return tasks.Task{}
}

var addSub = []map[string]any{
	{"thought": "ler", "action": "read_file", "path": "calc.go"},
	{"thought": "acrescentar", "action": "edit_file", "path": "calc.go", "old": "", "new": "\nfunc Sub(a, b int) int { return a - b }\n"},
	{"thought": "testar", "action": "run_gates"},
	{"thought": "pronto", "action": "finish", "summary": "Sub adicionada"},
}

func TestObjectiveAppliesAutomaticallyAndUndo(t *testing.T) {
	e, _, _, proj := setup(t, addSub)
	kind, err := e.Send("adicione uma função Sub em calc.go")
	if err != nil || kind != "objective" {
		t.Fatalf("kind=%s err=%v", kind, err)
	}
	tk := waitTask(t, e, func(t tasks.Task) bool { return t.Status == tasks.Applied })
	if tk.Gates != "verdes" || !strings.Contains(tk.Diff, "+func Sub") {
		t.Fatalf("gates=%s diff=%s", tk.Gates, tk.Diff)
	}
	b, _ := os.ReadFile(filepath.Join(proj, "calc.go"))
	if !strings.Contains(string(b), "func Sub") {
		t.Fatal("mudança não aplicada")
	}
	if _, err := e.Send("desfaz"); err != nil {
		t.Fatal(err)
	}
	b, _ = os.ReadFile(filepath.Join(proj, "calc.go"))
	if strings.Contains(string(b), "func Sub") {
		t.Fatal("desfazer não voltou o arquivo")
	}
	if err := e.DeleteTask(tk.ID); err != nil || len(e.Tasks.List(proj)) != 0 {
		t.Fatalf("apagar falhou: %v", err)
	}
}

func TestSuggestLevelWaitsForApply(t *testing.T) {
	e, _, _, proj := setup(t, addSub)
	cfg := e.Config()
	cfg.Level = "sugerir"
	e.SaveConfig(cfg)
	e.Send("adicione uma função Sub em calc.go")
	waitTask(t, e, func(t tasks.Task) bool { return t.Status == tasks.Review })
	b, _ := os.ReadFile(filepath.Join(proj, "calc.go"))
	if strings.Contains(string(b), "func Sub") {
		t.Fatal("aplicou sem aprovação")
	}
	if _, err := e.Send("aplica"); err != nil {
		t.Fatal(err)
	}
	b, _ = os.ReadFile(filepath.Join(proj, "calc.go"))
	if !strings.Contains(string(b), "func Sub") {
		t.Fatal("aplicar não gravou")
	}
}

func TestOutsideFolderAsksOnceThenWorks(t *testing.T) {
	outside := t.TempDir()
	os.WriteFile(filepath.Join(outside, "notas.txt"), []byte("segredo do laboratório\n"), 0o644)
	e, f, ui, _ := setup(t, []map[string]any{
		{"thought": "listar", "action": "list_files", "path": outside},
		{"thought": "ler", "action": "read_file", "path": filepath.Join(outside, "notas.txt")},
		{"thought": "pronto", "action": "finish", "summary": "li as notas"},
	})
	e.Send("analise a pasta do laboratório e resuma")
	waitTask(t, e, func(t tasks.Task) bool { return t.Status == tasks.NoChanges })
	if len(ui.asked) != 1 {
		t.Fatalf("perguntou %d vezes", len(ui.asked))
	}
	f.mu.Lock()
	defer f.mu.Unlock()
	if !strings.Contains(strings.Join(f.prompts, "\n"), "segredo do laboratório") {
		t.Fatal("o agente não leu a pasta permitida")
	}
	if got := e.Config().AllowedDirs; len(got) != 1 || got[0] != outside {
		t.Fatalf("pasta não foi lembrada: %v", got)
	}
}

func TestOutsideFolderDenied(t *testing.T) {
	outside := t.TempDir()
	e, f, ui, _ := setup(t, []map[string]any{
		{"thought": "listar", "action": "list_files", "path": outside},
		{"thought": "pronto", "action": "finish", "summary": "não deu"},
	})
	ui.allow = false
	e.Send("analise a outra pasta agora")
	waitTask(t, e, func(t tasks.Task) bool { return t.Status == tasks.NoChanges })
	f.mu.Lock()
	defer f.mu.Unlock()
	if !strings.Contains(strings.Join(f.prompts, "\n"), "não permitiu") {
		t.Fatal("o agente não soube da recusa")
	}
}

func TestChatStreams(t *testing.T) {
	e, _, ui, _ := setup(t, nil)
	if kind, _ := e.Send("o que este projeto faz?"); kind != "chat" {
		t.Fatalf("kind=%s", kind)
	}
	deadline := time.Now().Add(5 * time.Second)
	for time.Now().Before(deadline) {
		ui.mu.Lock()
		got := ui.chat.String()
		ui.mu.Unlock()
		if got == "Olá! Sou o assistente." {
			return
		}
		time.Sleep(10 * time.Millisecond)
	}
	t.Fatalf("chat: %q", ui.chat.String())
}

func TestFailingTestsBecomeFixTask(t *testing.T) {
	e, _, _, proj := setup(t, []map[string]any{
		{"thought": "ler", "action": "read_file", "path": "calc.go"},
		{"thought": "corrigir", "action": "edit_file", "path": "calc.go", "old": "return a - b", "new": "return a + b"},
		{"thought": "testar", "action": "run_gates"},
		{"thought": "pronto", "action": "finish", "summary": "soma corrigida"},
	})
	os.WriteFile(filepath.Join(proj, "calc.go"), []byte("package calc\n\nfunc Add(a, b int) int { return a - b }\n"), 0o644)
	e.Send("roda os testes")
	tk := waitTask(t, e, func(t tasks.Task) bool { return t.Status == tasks.Applied })
	if !tk.Green {
		t.Fatal("tarefa de correção deveria estar no modo verde")
	}
	b, _ := os.ReadFile(filepath.Join(proj, "calc.go"))
	if !strings.Contains(string(b), "a + b") {
		t.Fatal("correção não aplicada")
	}
}

// Servidor MCP falso no lugar do ReVa (Ghidra).
func TestMCPToolCall(t *testing.T) {
	server := mcp.NewServer(&mcp.Implementation{Name: "reva-falso", Version: "1"}, nil)
	type args struct {
		Function string `json:"function" jsonschema:"nome da função"`
	}
	mcp.AddTool(server, &mcp.Tool{Name: "decompile_function", Description: "Decompila uma função"},
		func(ctx context.Context, req *mcp.CallToolRequest, a args) (*mcp.CallToolResult, any, error) {
			return &mcp.CallToolResult{Content: []mcp.Content{&mcp.TextContent{Text: "int " + a.Function + "(void) { return 42; }"}}}, nil, nil
		})
	h := mcp.NewStreamableHTTPHandler(func(*http.Request) *mcp.Server { return server }, nil)
	srv := httptest.NewServer(h)
	t.Cleanup(srv.Close) // roda depois do e.Close (ordem inversa), que fecha a conexão MCP

	e, f, _, _ := setup(t, []map[string]any{
		{"thought": "decompilar", "action": "mcp_call", "tool": "ReVa.decompile_function", "args": map[string]any{"function": "main"}},
		{"thought": "pronto", "action": "finish", "summary": "main devolve 42"},
	})
	cfg := e.Config()
	cfg.MCP = []config.MCPServer{{Name: "ReVa", URL: srv.URL, Enabled: true}}
	e.SaveConfig(cfg)
	deadline := time.Now().Add(10 * time.Second)
	for len(e.MCP.Tools()) == 0 && time.Now().Before(deadline) {
		time.Sleep(20 * time.Millisecond)
	}
	if len(e.MCP.Tools()) != 1 {
		t.Fatalf("ferramentas: %v status: %v", e.MCP.Tools(), e.MCP.Status())
	}
	e.Send("decompile a função main do binário")
	waitTask(t, e, func(t tasks.Task) bool { return t.Status == tasks.NoChanges })
	f.mu.Lock()
	defer f.mu.Unlock()
	all := strings.Join(f.prompts, "\n")
	if !strings.Contains(all, "ReVa.decompile_function") || !strings.Contains(all, "return 42") {
		t.Fatal("ferramenta MCP não apareceu no prompt ou não foi chamada")
	}
}

func TestPortClashWarning(t *testing.T) {
	e, _, _, _ := setup(t, nil)
	cfg := e.Config()
	cfg.BaseURL = "http://localhost:8080/v1"
	cfg.MCP = []config.MCPServer{{Name: "ReVa", URL: "http://localhost:8080/mcp/message", Enabled: true}}
	e.mu.Lock()
	e.cfg = cfg
	e.mu.Unlock()
	if !strings.Contains(e.Status().Warning, "mesma porta") {
		t.Fatal("sem aviso de porta repetida")
	}
}
