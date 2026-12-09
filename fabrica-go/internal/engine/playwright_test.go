package engine

import (
	"context"
	"net/http"
	"net/http/httptest"
	"os"
	"regexp"
	"strings"
	"testing"
	"time"

	"fabrica/internal/config"
	"fabrica/internal/tasks"
)

// Teste com o robô de tela de verdade (Playwright MCP via npx). Só roda com
// FABRICA_REAL_PLAYWRIGHT=1, porque baixa o pacote e abre um navegador.
// PLAYWRIGHT_EXECUTABLE aponta um Chromium já instalado, se houver.
func TestRealPlaywrightClicksButton(t *testing.T) {
	if os.Getenv("FABRICA_REAL_PLAYWRIGHT") != "1" {
		t.Skip("defina FABRICA_REAL_PLAYWRIGHT=1 para rodar")
	}
	page := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "text/html; charset=utf-8")
		w.Write([]byte(`<!doctype html><title>Login</title><h1 id="msg">Bem-vindo</h1>
<button onclick="document.getElementById('msg').textContent='Entrou!'">Entrar</button>`))
	}))
	defer page.Close()

	e, _, _, _ := setup(t, nil)
	cfg := e.Config()
	nav := config.PlaywrightServer()
	nav.Enabled = true
	nav.Args = append(nav.Args, "--headless", "--isolated")
	// só no teste: contêineres rodam como root e o Ubuntu 24.04 bloqueia o sandbox do Chrome
	nav.Args = append(nav.Args, "--no-sandbox")
	if exe := os.Getenv("PLAYWRIGHT_EXECUTABLE"); exe != "" {
		nav.Args = append(nav.Args, "--executable-path", exe)
	}
	cfg.MCP = []config.MCPServer{nav}
	e.SaveConfig(cfg)
	for deadline := time.Now().Add(3 * time.Minute); len(e.MCP.Tools()) == 0 && time.Now().Before(deadline); {
		time.Sleep(200 * time.Millisecond)
	}
	if len(e.MCP.Tools()) == 0 {
		t.Fatalf("robô não conectou: %+v", e.MCP.Status())
	}
	for _, tl := range e.MCP.Tools() {
		if tl.Name == "browser_click" || tl.Name == "browser_navigate" || tl.Name == "browser_type" {
			t.Logf("%s(%s)", tl.Name, tl.Params)
		}
	}
	ctx, cancel := context.WithTimeout(context.Background(), 2*time.Minute)
	defer cancel()
	if _, err := e.MCP.Call(ctx, "Navegador.browser_navigate", map[string]any{"url": page.URL}); err != nil {
		t.Fatal(err)
	}
	snap, err := e.MCP.Call(ctx, "Navegador.browser_snapshot", map[string]any{})
	if err != nil {
		t.Fatal(err)
	}
	m := regexp.MustCompile(`button "Entrar" \[ref=(\w+)\]`).FindStringSubmatch(snap)
	if m == nil {
		t.Fatalf("botão não apareceu no snapshot:\n%s", snap)
	}
	out, err := e.MCP.Call(ctx, "Navegador.browser_click", map[string]any{"element": "botão Entrar", "target": m[1]})
	if err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(out, "Entrou!") {
		snap, _ = e.MCP.Call(ctx, "Navegador.browser_snapshot", map[string]any{})
		if !strings.Contains(snap, "Entrou!") {
			t.Fatalf("o clique não mudou a página:\n%s", snap)
		}
	}
	t.Logf("%d ferramentas do robô; clique funcionou", len(e.MCP.Tools()))
}

// O agente usa o robô de verdade a partir de um pedido em português.
func TestRealPlaywrightAgentTestsButton(t *testing.T) {
	if os.Getenv("FABRICA_REAL_PLAYWRIGHT") != "1" {
		t.Skip("defina FABRICA_REAL_PLAYWRIGHT=1 para rodar")
	}
	page := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "text/html; charset=utf-8")
		w.Write([]byte(`<!doctype html><title>Login</title><h1 id="msg">Bem-vindo</h1>
<button onclick="document.getElementById('msg').textContent='Entrou!'">Entrar</button>`))
	}))
	defer page.Close()
	// refs do snapshot são estáveis para a mesma página; descobrimos antes
	e0, _, _, _ := setup(t, nil)
	nav := config.PlaywrightServer()
	nav.Enabled = true
	nav.Args = append(nav.Args, "--headless", "--isolated")
	nav.Args = append(nav.Args, "--no-sandbox") // só no teste (veja acima)
	if exe := os.Getenv("PLAYWRIGHT_EXECUTABLE"); exe != "" {
		nav.Args = append(nav.Args, "--executable-path", exe)
	}
	waitTools := func(e *Engine) {
		cfg := e.Config()
		cfg.MCP = []config.MCPServer{nav}
		e.SaveConfig(cfg)
		for deadline := time.Now().Add(3 * time.Minute); len(e.MCP.Tools()) == 0 && time.Now().Before(deadline); {
			time.Sleep(200 * time.Millisecond)
		}
	}
	waitTools(e0)
	ctx := context.Background()
	e0.MCP.Call(ctx, "Navegador.browser_navigate", map[string]any{"url": page.URL})
	snap, _ := e0.MCP.Call(ctx, "Navegador.browser_snapshot", map[string]any{})
	m := regexp.MustCompile(`button "Entrar" \[ref=(\w+)\]`).FindStringSubmatch(snap)
	if m == nil {
		t.Fatalf("snapshot sem o botão:\n%s", snap)
	}
	e0.Close()

	e, f, _, _ := setup(t, []map[string]any{
		{"thought": "abrir", "action": "mcp_call", "tool": "Navegador.browser_navigate", "args": map[string]any{"url": page.URL}},
		{"thought": "ver", "action": "mcp_call", "tool": "Navegador.browser_snapshot", "args": map[string]any{}},
		{"thought": "clicar", "action": "mcp_call", "tool": "Navegador.browser_click", "args": map[string]any{"element": "Entrar", "target": m[1]}},
		{"thought": "pronto", "action": "finish", "summary": "o botão Entrar funciona: a página mostra Entrou!"},
	})
	waitTools(e)
	e.Send("teste o botão Entrar do site em " + page.URL)
	tk := waitTask(t, e, func(t tasks.Task) bool { return t.Status == tasks.NoChanges || t.Status == tasks.Failed })
	f.mu.Lock()
	defer f.mu.Unlock()
	all := strings.Join(f.prompts, "\n")
	if !strings.Contains(all, "Navegador.browser_click") || !strings.Contains(all, "Entrou!") {
		t.Fatalf("o agente não usou o robô ou o clique não teve efeito (status %s: %s)\n%s", tk.Status, tk.Summary, f.prompts[len(f.prompts)-1])
	}
}
