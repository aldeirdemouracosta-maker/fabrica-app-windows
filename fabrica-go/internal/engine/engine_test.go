package engine

import (
	"archive/zip"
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

	"fabrica/internal/agent"
	"fabrica/internal/config"
	"fabrica/internal/schedule"
	"fabrica/internal/tasks"
)

// fakeAI responde /models e /chat/completions com ações roteirizadas.
type fakeAI struct {
	mu       sync.Mutex
	actions  []map[string]any
	prompts  []string
	sawTools bool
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
			Format   any                        `json:"response_format"`
			Tools    any                        `json:"tools"`
		}
		json.NewDecoder(r.Body).Decode(&req)
		f.mu.Lock()
		if req.Tools != nil {
			f.sawTools = true
		}
		var parts []string // todas as mensagens (sistema + usuário)
		for _, m := range req.Messages {
			parts = append(parts, m.Content)
		}
		f.prompts = append(f.prompts, strings.Join(parts, "\n"))
		content := "Olá! Sou o assistente."
		pieces := []string{"Olá! ", "Sou o assistente."}
		if req.Format != nil && len(f.actions) > 0 { // passo do agente
			b, _ := json.Marshal(f.actions[0])
			if len(f.actions) > 1 {
				f.actions = f.actions[1:]
			}
			content = string(b)
			pieces = strings.Split(content, "") // um "token" por caractere
		}
		f.mu.Unlock()
		if req.Stream {
			w.Header().Set("Content-Type", "text/event-stream")
			for _, p := range pieces {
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
	if m, ok := data.(map[string]any); ok && ev == "step" {
		ev += ":" + m["event"].(agent.Event).Kind
	}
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
	waitTask(t, e, func(t tasks.Task) bool { return t.Status == tasks.Answered })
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
	waitTask(t, e, func(t tasks.Task) bool { return t.Status == tasks.Answered })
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

func TestReviewSurvivesRestart(t *testing.T) {
	e, _, _, proj := setup(t, addSub)
	cfg := e.Config()
	cfg.Level = "sugerir"
	e.SaveConfig(cfg)
	e.Send("adicione uma função Sub em calc.go")
	tk := waitTask(t, e, func(t tasks.Task) bool { return t.Status == tasks.Review })
	e.Close()
	e2 := New(e.dataDir, &fakeUI{})
	defer e2.Close()
	e2.OpenProject(proj)
	if err := e2.ApplyTask(tk.ID); err != nil {
		t.Fatalf("depois de reabrir: %v", err)
	}
	b, _ := os.ReadFile(filepath.Join(proj, "calc.go"))
	if !strings.Contains(string(b), "func Sub") {
		t.Fatal("não aplicou depois de reabrir")
	}
}

func TestRunCommandAsksAndRuns(t *testing.T) {
	e, f, ui, _ := setup(t, []map[string]any{
		{"thought": "instalar", "action": "run_command", "command": "echo fabrica-ok"},
		{"thought": "versão", "action": "run_command", "command": "go version"},
		{"thought": "pronto", "action": "finish", "summary": "rodei"},
	})
	e.Send("instale as dependências do projeto")
	waitTask(t, e, func(t tasks.Task) bool { return t.Status == tasks.NoChanges })
	if len(ui.asked) != 1 { // "go version" é só leitura: não pergunta
		t.Fatalf("perguntou %d vezes: %v", len(ui.asked), ui.asked)
	}
	f.mu.Lock()
	defer f.mu.Unlock()
	if !strings.Contains(strings.Join(f.prompts, "\n"), "fabrica-ok") {
		t.Fatal("saída do comando não voltou para o agente")
	}
}

func TestRunCommandDenied(t *testing.T) {
	e, f, ui, proj := setup(t, []map[string]any{
		{"thought": "criar", "action": "run_command", "command": "echo x > criado.txt"},
		{"thought": "pronto", "action": "finish", "summary": "não deixou"},
	})
	ui.allow = false
	e.Send("crie o arquivo criado.txt agora")
	waitTask(t, e, func(t tasks.Task) bool { return t.Status == tasks.NoChanges })
	if fileExists(filepath.Join(proj, "criado.txt")) {
		t.Fatal("rodou sem permissão")
	}
	f.mu.Lock()
	defer f.mu.Unlock()
	if !strings.Contains(strings.Join(f.prompts, "\n"), "NÃO permitiu") {
		t.Fatal("o agente não soube da recusa")
	}
}

func TestTokenProgressEvents(t *testing.T) {
	e, _, ui, _ := setup(t, addSub)
	e.Send("adicione uma função Sub em calc.go")
	waitTask(t, e, func(t tasks.Task) bool { return t.Status == tasks.Applied })
	ui.mu.Lock()
	defer ui.mu.Unlock()
	if !strings.Contains(strings.Join(ui.events, " "), "step:tokens") {
		t.Fatal("sem eventos de progresso da geração")
	}
}

func TestReadFileForViewer(t *testing.T) {
	e, _, ui, _ := setup(t, nil)
	if text, err := e.ReadFile("calc.go"); err != nil || !strings.Contains(text, "func Add") {
		t.Fatalf("%q %v", text, err)
	}
	if _, err := e.ReadFile(filepath.Join(t.TempDir(), "x.txt")); err == nil {
		t.Fatal("leu fora do projeto sem permissão")
	}
	if len(ui.asked) != 0 {
		t.Fatal("o visualizador não pode perguntar permissão")
	}
}

func TestUnrelatedGoalHidesGhidraTools(t *testing.T) {
	server := mcp.NewServer(&mcp.Implementation{Name: "reva-falso", Version: "1"}, nil)
	mcp.AddTool(server, &mcp.Tool{Name: "list_functions", Description: "Lista funções"},
		func(ctx context.Context, req *mcp.CallToolRequest, a struct{}) (*mcp.CallToolResult, any, error) {
			return &mcp.CallToolResult{Content: []mcp.Content{&mcp.TextContent{Text: "main"}}}, nil, nil
		})
	srv := httptest.NewServer(mcp.NewStreamableHTTPHandler(func(*http.Request) *mcp.Server { return server }, nil))
	t.Cleanup(srv.Close)
	e, f, _, _ := setup(t, []map[string]any{{"thought": "pronto", "action": "finish", "summary": "ok"}})
	cfg := e.Config()
	cfg.MCP = []config.MCPServer{{Name: "ReVa", URL: srv.URL, Enabled: true}}
	e.SaveConfig(cfg)
	for deadline := time.Now().Add(10 * time.Second); len(e.MCP.Tools()) == 0 && time.Now().Before(deadline); {
		time.Sleep(20 * time.Millisecond)
	}
	e.Send("adicione um comentário em calc.go")
	waitTask(t, e, func(t tasks.Task) bool { return t.Status == tasks.NoChanges })
	f.mu.Lock()
	defer f.mu.Unlock()
	if strings.Contains(strings.Join(f.prompts, "\n"), "ReVa.list_functions") {
		t.Fatal("ferramentas do Ghidra no prompt de um pedido comum")
	}
}

func TestRemoveProjectClearsTasksAndStopsReopening(t *testing.T) {
	e, _, _, proj := setup(t, []map[string]any{{"thought": "pronto", "action": "finish", "summary": "nada"}})
	e.Send("adicione um comentário em calc.go")
	waitTask(t, e, func(t tasks.Task) bool { return t.Status == tasks.NoChanges })
	if got := e.Config().Recent; len(got) != 1 || got[0] != proj {
		t.Fatalf("recentes: %v", got)
	}
	if err := e.RemoveProject(proj); err != nil {
		t.Fatal(err)
	}
	cfg := e.Config()
	if e.Project() != "" || cfg.LastProject != "" || len(cfg.Recent) != 0 {
		t.Fatalf("projeto continua preso: %q %q %v", e.Project(), cfg.LastProject, cfg.Recent)
	}
	if n := len(e.Tasks.List(proj)); n != 0 {
		t.Fatalf("%d tarefa(s) ficaram", n)
	}
	if !fileExists(filepath.Join(proj, "calc.go")) {
		t.Fatal("remover da lista não pode apagar os arquivos")
	}
	// reabrir o programa não traz o projeto de volta
	e2 := New(e.dataDir, &fakeUI{})
	defer e2.Close()
	if c := e2.Config(); c.LastProject != "" || len(c.Recent) != 0 || len(e2.Tasks.List(proj)) != 0 {
		t.Fatalf("voltou depois de reabrir: %+v", c)
	}
}

func TestQueuedTaskForOtherProjectWaitsNotCancelled(t *testing.T) {
	e, _, _, projA := setup(t, addSub)
	// abre um segundo projeto (vira o ativo na tela)
	projB := t.TempDir()
	os.WriteFile(filepath.Join(projB, "x.txt"), []byte("b"), 0o644)
	if err := e.OpenProject(projB); err != nil {
		t.Fatal(err)
	}
	// enfileira uma tarefa para o projeto A, que não está aberto
	tk := e.AddTaskFor(projA, e.Conv.Default(projA), "adicione uma função Sub em calc.go", false, "adicione uma função Sub em calc.go")
	// não pode ser cancelada ("projeto trocado"): tem que esperar na fila
	time.Sleep(400 * time.Millisecond)
	got, _ := e.Tasks.Get(tk.ID)
	if got.Status != tasks.Queued {
		t.Fatalf("tarefa de outro projeto deveria esperar na fila, veio: %s (%s)", got.Status, got.Summary)
	}
	// ao reabrir o projeto A, ela roda e aplica
	if err := e.OpenProject(projA); err != nil {
		t.Fatal(err)
	}
	waitTask(t, e, func(x tasks.Task) bool { return x.ID == tk.ID && x.Status == tasks.Applied })
}

func TestCloseProject(t *testing.T) {
	e, _, _, proj := setup(t, nil)
	e.CloseProject()
	if e.Project() != "" || e.Config().LastProject != "" {
		t.Fatal("não fechou")
	}
	if got := e.Config().Recent; len(got) != 1 || got[0] != proj {
		t.Fatal("fechar não deve tirar dos recentes")
	}
	if _, err := e.Send("adicione algo em calc.go"); err == nil {
		t.Fatal("sem projeto aberto, pedido de mudança deveria pedir projeto")
	}
}

func TestUITestSkillOnPygameProject(t *testing.T) {
	e, f, ui, proj := setup(t, []map[string]any{{"thought": "pronto", "action": "finish", "summary": "ok"}})
	os.WriteFile(filepath.Join(proj, "jogo.py"), []byte("import pygame\n"), 0o644)
	if kind, err := e.Send("crie testes de tela para o jogo"); err != nil || kind != "ui_test" {
		t.Fatalf("kind=%s err=%v", kind, err)
	}
	tk := waitTask(t, e, func(t tasks.Task) bool { return t.Status != tasks.Queued && t.Status != tasks.Running })
	if !tk.Green {
		t.Fatal("testes de tela devem trabalhar até passarem (modo verde)")
	}
	f.mu.Lock()
	defer f.mu.Unlock()
	if !strings.Contains(strings.Join(f.prompts, "\n"), "pygame.event.post") {
		t.Fatal("o modelo de teste de pygame não foi para o agente")
	}
	ui.mu.Lock()
	defer ui.mu.Unlock()
	if !strings.Contains(strings.Join(ui.events, " "), "notice") {
		t.Fatal("sem aviso de qual ferramenta foi escolhida")
	}
}

func TestUITestSkillWithoutInterface(t *testing.T) {
	e, _, _, _ := setup(t, nil)
	if _, err := e.Send("crie testes de tela"); err == nil || !strings.Contains(err.Error(), "não achei uma interface") {
		t.Fatalf("esperava explicação, veio %v", err)
	}
}

func writeZip(t *testing.T, path string, files map[string]string) {
	t.Helper()
	f, err := os.Create(path)
	if err != nil {
		t.Fatal(err)
	}
	w := zip.NewWriter(f)
	for name, body := range files {
		fw, _ := w.Create(name)
		fw.Write([]byte(body))
	}
	w.Close()
	f.Close()
}

func TestImportZipOpensProject(t *testing.T) {
	e, _, _, _ := setup(t, nil)
	cfg := e.Config()
	cfg.ProjectsDir = t.TempDir()
	e.SaveConfig(cfg)
	z := filepath.Join(t.TempDir(), "tatu-escavador.zip")
	writeZip(t, z, map[string]string{"tatu-escavador/jogo.py": "import pygame\n"})
	dest, err := e.ImportZip(z)
	if err != nil {
		t.Fatal(err)
	}
	if e.Project() != dest || filepath.Base(dest) != "tatu-escavador" || !fileExists(filepath.Join(dest, "jogo.py")) {
		t.Fatalf("projeto %q (%q)", e.Project(), dest)
	}
	// abrir um .zip pelo caminho também importa
	z2 := filepath.Join(t.TempDir(), "outro.zip")
	writeZip(t, z2, map[string]string{"a.py": "x = 1\n"})
	if err := e.OpenProject(z2); err != nil || filepath.Base(e.Project()) != "outro" {
		t.Fatalf("%v %q", err, e.Project())
	}
}

func TestAgentReadsZipInsideProject(t *testing.T) {
	e, f, _, proj := setup(t, []map[string]any{
		{"thought": "ver o zip", "action": "read_file", "path": "pacote.zip"},
		{"thought": "ler de dentro", "action": "read_file", "path": "pacote.zip!src/segredo.py"},
		{"thought": "pronto", "action": "finish", "summary": "li o zip"},
	})
	writeZip(t, filepath.Join(proj, "pacote.zip"), map[string]string{"src/segredo.py": "SENHA = 'tatu123'\n"})
	e.Send("analise o conteúdo do pacote.zip")
	waitTask(t, e, func(t tasks.Task) bool { return t.Status == tasks.Answered })
	f.mu.Lock()
	defer f.mu.Unlock()
	all := strings.Join(f.prompts, "\n")
	if !strings.Contains(all, "src/segredo.py (") || !strings.Contains(all, "SENHA = 'tatu123'") {
		t.Fatal("o agente não listou ou não leu o conteúdo do zip")
	}
	if text, err := e.ReadFile("pacote.zip!src/segredo.py"); err != nil || !strings.Contains(text, "tatu123") {
		t.Fatalf("visualizador: %q %v", text, err)
	}
}

func TestSkillCommandAndUseSkill(t *testing.T) {
	e, f, _, _ := setup(t, []map[string]any{
		{"thought": "ler a skill", "action": "use_skill", "skill": "escrever-testes"},
		{"thought": "pronto", "action": "finish", "summary": "ok"},
	})
	// chamada direta: /revisar-codigo
	if kind, err := e.Send("/revisar-codigo veja o calc.go"); err != nil || kind != "skill" {
		t.Fatalf("%s %v", kind, err)
	}
	waitTask(t, e, func(t tasks.Task) bool { return t.Status == tasks.NoChanges })
	f.mu.Lock()
	all := strings.Join(f.prompts, "\n")
	f.mu.Unlock()
	for _, want := range []string{"Siga a skill revisar-codigo", "PEDIDO: veja o calc.go", "SKILLS (use_skill", "- escrever-testes:", "Escrever testes"} {
		if !strings.Contains(all, want) {
			t.Errorf("faltou %q no prompt", want)
		}
	}
	// desligar tira do catálogo
	e.SetEnabled("escrever-testes", false)
	sk, _ := e.Skills()
	for _, s := range sk {
		if s.Name == "escrever-testes" && s.Enabled {
			t.Fatal("não desligou")
		}
	}
}

func TestFollowUpGetsConversationContext(t *testing.T) {
	e, f, _, _ := setup(t, addSub)
	e.Send("adicione uma função Sub em calc.go")
	waitTask(t, e, func(t tasks.Task) bool { return t.Status == tasks.Applied })
	f.mu.Lock()
	f.actions = []map[string]any{{"thought": "ok", "action": "finish", "summary": "feito"}}
	f.prompts = nil
	f.mu.Unlock()
	e.Send("agora faça uma por uma")
	waitTask(t, e, func(t tasks.Task) bool {
		return t.Goal == "agora faça uma por uma" && t.Status != tasks.Queued && t.Status != tasks.Running
	})
	f.mu.Lock()
	defer f.mu.Unlock()
	p := strings.Join(f.prompts, "\n")
	for _, want := range []string{"PEDIDO ATUAL: agora faça uma por uma", "adicione uma função Sub", "Sub adicionada"} {
		if !strings.Contains(p, want) {
			t.Fatalf("faltou %q no pedido ao modelo", want)
		}
	}
}

func TestRepeatedActionWarnsInsteadOfFailing(t *testing.T) {
	read := map[string]any{"thought": "ler", "action": "read_file", "path": "calc.go"}
	e, _, _, _ := setup(t, []map[string]any{read, read, read, {"thought": "pronto", "action": "finish", "summary": "li o arquivo"}})
	e.Send("melhore o calc.go")
	tk := waitTask(t, e, func(t tasks.Task) bool { return t.Status != tasks.Queued && t.Status != tasks.Running })
	if tk.Status == tasks.Failed || !strings.Contains(tk.Summary, "li o arquivo") {
		t.Fatalf("status=%s resumo=%s", tk.Status, tk.Summary)
	}
	warned := false
	for _, st := range tk.Steps {
		warned = warned || strings.Contains(st.Output, "AVISO")
	}
	if !warned {
		t.Fatal("o modelo não foi avisado da repetição")
	}
}

func TestZipOnlyProjectIsUnpackedOnOpen(t *testing.T) {
	e, _, _, _ := setup(t, addSub)
	proj := t.TempDir()
	writeZip(t, filepath.Join(proj, "jogo.zip"), map[string]string{"jogo/main.py": "print('oi')\n", "jogo/README.md": "# jogo\n"})
	os.WriteFile(filepath.Join(proj, "LEIA.txt"), []byte("notas"), 0o644)
	if err := e.OpenProject(proj); err != nil {
		t.Fatal(err)
	}
	if b, err := os.ReadFile(filepath.Join(proj, "main.py")); err != nil || string(b) != "print('oi')\n" {
		t.Fatalf("não descompactou: %v", err)
	}
	if _, err := os.Stat(filepath.Join(proj, "jogo.zip")); err != nil {
		t.Fatal("o .zip deveria continuar na pasta")
	}
	// com código já presente, nada é descompactado
	other := t.TempDir()
	os.WriteFile(filepath.Join(other, "app.py"), []byte("x = 1\n"), 0o644)
	writeZip(t, filepath.Join(other, "backup.zip"), map[string]string{"velho.py": "y = 2\n"})
	e.OpenProject(other)
	if _, err := os.Stat(filepath.Join(other, "velho.py")); err == nil {
		t.Fatal("não deveria descompactar quando o projeto já tem código")
	}
}

func TestAnalyzeQuestionReadsButDoesNotEdit(t *testing.T) {
	e, f, _, proj := setup(t, []map[string]any{
		{"thought": "ler", "action": "read_file", "path": "calc.go"},
		{"thought": "mudar", "action": "edit_file", "path": "calc.go", "old": "func Add", "new": "// x\nfunc Add"},
		{"thought": "pronto", "action": "finish", "summary": "1. calc.go: falta a função Sub"},
	})
	kind, _ := e.Send("quais pendências ele ainda possui?")
	if kind != "analyze" {
		t.Fatalf("kind=%s", kind)
	}
	tk := waitTask(t, e, func(t tasks.Task) bool { return t.Status != tasks.Queued && t.Status != tasks.Running })
	if tk.Status != tasks.Answered || !strings.Contains(tk.Summary, "falta a função Sub") {
		t.Fatalf("resumo=%s", tk.Summary)
	}
	if b, _ := os.ReadFile(filepath.Join(proj, "calc.go")); strings.Contains(string(b), "// x") {
		t.Fatal("análise não pode alterar arquivos")
	}
	f.mu.Lock()
	defer f.mu.Unlock()
	if !strings.Contains(strings.Join(f.prompts, "\n"), "MODO ANÁLISE") {
		t.Fatal("o modelo não soube que era só análise")
	}
}

func TestAssistantRulesAndProjectCommand(t *testing.T) {
	e, f, _, proj := setup(t, []map[string]any{{"thought": "ok", "action": "finish", "summary": "feito"}})
	os.MkdirAll(filepath.Join(proj, ".claude", "commands"), 0o755)
	os.WriteFile(filepath.Join(proj, ".claude", "commands", "explique.md"), []byte("---\ndescription: Explica um arquivo\n---\nExplique o arquivo $ARGUMENTS para um iniciante.\n"), 0o644)
	cfg := e.Config()
	cfg.Assistant = "testador"
	e.SaveConfig(cfg)
	if _, ok := skillsHas(e, "explique"); !ok {
		t.Fatal("comando do projeto não aparece")
	}
	kind, err := e.Send("/explique calc.go")
	if kind != "skill" || err != nil {
		t.Fatalf("kind=%s err=%v", kind, err)
	}
	tk := waitTask(t, e, func(t tasks.Task) bool { return t.Status != tasks.Queued && t.Status != tasks.Running })
	if tk.Assistant != "testador" {
		t.Fatalf("assistente=%q", tk.Assistant)
	}
	f.mu.Lock()
	defer f.mu.Unlock()
	p := strings.Join(f.prompts, "\n")
	if !strings.Contains(p, "Explique o arquivo calc.go para um iniciante") || !strings.Contains(p, "ASSISTENTE: Testador") {
		t.Fatal("o pedido não levou o comando expandido e as regras do assistente")
	}
}

func skillsHas(e *Engine, name string) (string, bool) {
	for _, c := range e.Commands() {
		if c.Name == name {
			return c.Description, true
		}
	}
	return "", false
}

func TestScheduledTaskFiresWhileProjectOpen(t *testing.T) {
	e, _, _, _ := setup(t, []map[string]any{{"thought": "ok", "action": "finish", "summary": "feito"}})
	if _, err := e.Sched.Add(e.Project(), e.ActiveConv(), "roda os testes", schedule.Interval, "", 1, time.Time{}); err != nil {
		t.Fatal(err)
	}
	for _, sc := range e.Sched.Due(time.Now().Add(2 * time.Minute)) {
		e.runScheduled(sc)
	}
	waitTask(t, e, func(t tasks.Task) bool {
		return strings.HasPrefix(t.Goal, "⏰") && t.Status != tasks.Queued && t.Status != tasks.Running
	})
}

func TestScheduledTaskSkippedWhenProjectClosed(t *testing.T) {
	e, _, _, _ := setup(t, nil)
	proj := e.Project()
	e.Sched.Add(proj, e.ActiveConv(), "roda os testes", schedule.Interval, "", 1, time.Time{})
	e.CloseProject()
	for _, sc := range e.Sched.Due(time.Now().Add(2 * time.Minute)) {
		e.runScheduled(sc)
	}
	time.Sleep(200 * time.Millisecond)
	if len(e.Tasks.List(proj)) != 0 {
		t.Fatal("não deveria disparar com o projeto fechado")
	}
}

func TestProjectFilesListsProjectTree(t *testing.T) {
	e, _, _, proj := setup(t, nil)
	os.WriteFile(filepath.Join(proj, "util.go"), []byte("package calc\n"), 0o644)
	files, truncated := e.ProjectFiles()
	if truncated {
		t.Fatal("não deveria estar cortado")
	}
	joined := strings.Join(files, ",")
	for _, want := range []string{"calc.go", "calc_test.go", "go.mod", "util.go"} {
		if !strings.Contains(joined, want) {
			t.Fatalf("faltou %s em %v", want, files)
		}
	}
	e.CloseProject()
	if files, ok := e.ProjectFiles(); files != nil || ok {
		t.Fatalf("sem projeto deveria vir vazio: %v %v", files, ok)
	}
}

func TestConversationsIsolateTasksAndContext(t *testing.T) {
	e, f, _, _ := setup(t, addSub)
	// conversa 1 (a padrão): adiciona Sub
	e.Send("adicione uma função Sub em calc.go")
	waitTask(t, e, func(t tasks.Task) bool { return t.Status == tasks.Applied })

	// cria e troca para a conversa 2
	c2 := e.Conv.Create(e.Project(), "outra")
	if err := e.Conv.Switch(e.Project(), c2.ID); err != nil {
		t.Fatal(err)
	}
	f.mu.Lock()
	f.actions = []map[string]any{{"thought": "ok", "action": "finish", "summary": "nada a ver com Sub"}}
	f.prompts = nil
	f.mu.Unlock()
	e.Send("agora faça uma por uma") // pedido de continuação: NÃO deveria ver a tarefa da conv 1
	waitTask(t, e, func(t tasks.Task) bool {
		return t.Goal == "agora faça uma por uma" && t.Status != tasks.Queued && t.Status != tasks.Running
	})
	f.mu.Lock()
	p := strings.Join(f.prompts, "\n")
	f.mu.Unlock()
	if strings.Contains(p, "Sub adicionada") {
		t.Fatal("a conversa 2 não deveria ver o contexto da conversa 1")
	}

	// a tela só mostra as tarefas da conversa ativa (conv 2): 1 tarefa
	if list := e.Tasks.ListConv(e.Project(), c2.ID, e.Conv.Default(e.Project())); len(list) != 1 {
		t.Fatalf("conv 2 deveria ter 1 tarefa, tem %d", len(list))
	}
	// volta para a conversa 1: a tarefa do Sub continua lá
	if err := e.Conv.Switch(e.Project(), e.Conv.Default(e.Project())); err != nil {
		t.Fatal(err)
	}
	list1 := e.Tasks.ListConv(e.Project(), e.ActiveConv(), e.Conv.Default(e.Project()))
	if len(list1) != 1 || !strings.Contains(list1[0].Goal, "Sub") {
		t.Fatalf("conv 1 deveria ter só a tarefa do Sub: %+v", list1)
	}
}

func TestDeleteConversationRemovesItsTasksOnly(t *testing.T) {
	e, _, _, _ := setup(t, addSub)
	e.Send("adicione uma função Sub em calc.go")
	waitTask(t, e, func(t tasks.Task) bool { return t.Status == tasks.Applied })
	first := e.ActiveConv()
	c2 := e.Conv.Create(e.Project(), "outra")
	// não dá para apagar a única conversa restante antes de criar outra tarefa nela;
	// apagar c2 (sem tarefas) deve devolver a primeira como ativa
	via := API_DeleteConversation(e, c2.ID)
	if via["error"] != nil {
		t.Fatalf("erro inesperado: %v", via)
	}
	if e.Conv.Ensure(e.Project()).ID != first {
		t.Fatal("deveria voltar para a primeira conversa")
	}
	if list := e.Tasks.ListConv(e.Project(), first, e.Conv.Default(e.Project())); len(list) != 1 {
		t.Fatal("a tarefa da primeira conversa não deveria ter sido tocada")
	}
}

// API_DeleteConversation espelha o que internal/api.DeleteConversation faz,
// sem importar o pacote api (que importaria engine, criando ciclo no teste).
func API_DeleteConversation(e *Engine, id string) map[string]any {
	next, err := e.Conv.Delete(e.Project(), id)
	if err != nil {
		return map[string]any{"error": err.Error()}
	}
	e.Tasks.DeleteConv(e.Project(), id, e.Conv.Default(e.Project()))
	return map[string]any{"conversation": next, "error": nil}
}

func TestNoNativeToolsConfigSkipsToolCallAttempt(t *testing.T) {
	e, f, _, _ := setup(t, []map[string]any{{"thought": "ok", "action": "finish", "summary": "sem tools"}})
	cfg := e.Config()
	cfg.NoNativeTools = true
	if err := e.SaveConfig(cfg); err != nil {
		t.Fatal(err)
	}
	f.mu.Lock()
	f.sawTools = false
	f.mu.Unlock()
	e.Send("corrija algo pequeno")
	tk := waitTask(t, e, func(t tasks.Task) bool { return t.Status != tasks.Queued && t.Status != tasks.Running })
	if tk.Summary != "sem tools" {
		t.Fatalf("resumo=%s", tk.Summary)
	}
	f.mu.Lock()
	defer f.mu.Unlock()
	if f.sawTools {
		t.Fatal("com no_native_tools, nenhum pedido deveria mandar o campo tools")
	}
}

func TestNativeToolsAttemptedByDefaultThenFallsBack(t *testing.T) {
	e, f, _, _ := setup(t, []map[string]any{{"thought": "ok", "action": "finish", "summary": "via schema"}})
	f.mu.Lock()
	f.sawTools = false
	f.mu.Unlock()
	e.Send("corrija algo pequeno")
	tk := waitTask(t, e, func(t tasks.Task) bool { return t.Status != tasks.Queued && t.Status != tasks.Running })
	if tk.Summary != "via schema" {
		t.Fatalf("resumo=%s", tk.Summary)
	}
	f.mu.Lock()
	defer f.mu.Unlock()
	if !f.sawTools {
		t.Fatal("por padrão, o Fábrica deveria tentar o tool calling nativo primeiro")
	}
}

// /corrigir-seguranca vira tarefa que segue a skill e enxerga as ferramentas do
// Strix; um pedido comum não as recebe.
func TestFixSecurityCommandGetsStrixTools(t *testing.T) {
	server := mcp.NewServer(&mcp.Implementation{Name: "strix-falso", Version: "1"}, nil)
	mcp.AddTool(server, &mcp.Tool{Name: "auditar_seguranca", Description: "Audita a segurança"},
		func(ctx context.Context, req *mcp.CallToolRequest, a struct{}) (*mcp.CallToolResult, any, error) {
			return &mcp.CallToolResult{Content: []mcp.Content{&mcp.TextContent{Text: "ok"}}}, nil, nil
		})
	srv := httptest.NewServer(mcp.NewStreamableHTTPHandler(func(*http.Request) *mcp.Server { return server }, nil))
	t.Cleanup(srv.Close)
	e, f, _, _ := setup(t, []map[string]any{{"thought": "pronto", "action": "finish", "summary": "ok"}, {"thought": "pronto", "action": "finish", "summary": "ok"}})
	cfg := e.Config()
	cfg.MCP = []config.MCPServer{{Name: "Strix", URL: srv.URL, Enabled: true}}
	e.SaveConfig(cfg)
	for deadline := time.Now().Add(10 * time.Second); len(e.MCP.Tools()) == 0 && time.Now().Before(deadline); {
		time.Sleep(20 * time.Millisecond)
	}
	e.Send("adicione um comentário em calc.go")
	waitTask(t, e, func(t tasks.Task) bool { return t.Status == tasks.NoChanges })
	f.mu.Lock()
	common := strings.Join(f.prompts, "\n")
	f.mu.Unlock()
	if strings.Contains(common, "Strix.auditar_seguranca") {
		t.Fatal("ferramentas do Strix no prompt de um pedido comum")
	}
	e.Send("/corrigir-seguranca")
	waitTask(t, e, func(t tasks.Task) bool {
		return strings.Contains(t.Goal, "corrigir-seguranca") && t.Status != tasks.Queued && t.Status != tasks.Running
	})
	f.mu.Lock()
	defer f.mu.Unlock()
	all := strings.Join(f.prompts, "\n")
	if !strings.Contains(all, "Strix.auditar_seguranca") || !strings.Contains(all, "comparar_auditorias") {
		t.Fatal("o comando /corrigir-seguranca não entregou a skill e as ferramentas do Strix à IA")
	}
}
