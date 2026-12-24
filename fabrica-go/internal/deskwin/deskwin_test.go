package deskwin

import (
	"context"
	"os/exec"
	"strings"
	"testing"
	"time"

	"fabrica/internal/config"
	"fabrica/internal/mcpx"
)

// TestServerSpeaksMCP sobe o servidor de desktop de verdade (via python3) e
// confere que o cliente MCP do Fábrica conecta, lista as ferramentas e chama
// uma delas. Sem pywinauto (ex.: no Linux do CI), as ferramentas respondem um
// erro claro — o que valida o protocolo de ponta a ponta mesmo sem Windows.
func TestServerSpeaksMCP(t *testing.T) {
	if _, err := exec.LookPath("python3"); err != nil {
		t.Skip("python3 não disponível")
	}
	path, err := Materialize(t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	srv := Server(path)
	srv.Command = "python3" // garante o binário no ambiente de teste
	srv.Enabled = true

	m := mcpx.NewManager()
	defer m.CloseAll()
	ctx, cancel := context.WithTimeout(context.Background(), 30*time.Second)
	defer cancel()
	m.Connect(ctx, []config.MCPServer{srv})

	tools := m.Tools()
	want := map[string]bool{"abrir": false, "arvore": false, "clicar": false, "digitar": false, "print": false, "fechar": false}
	for _, tl := range tools {
		if tl.Server == Name {
			want[tl.Name] = true
		}
	}
	for name, found := range want {
		if !found {
			t.Fatalf("ferramenta %q não apareceu (tools=%v)", name, tools)
		}
	}

	// chamar 'abrir' sem Windows deve falhar com mensagem clara, não travar
	_, err = m.Call(ctx, Name+".abrir", map[string]any{"exe": "qualquer.exe"})
	if err == nil {
		t.Fatal("esperava erro sem pywinauto")
	}
	if !strings.Contains(err.Error(), "pywinauto") {
		t.Fatalf("erro deveria citar pywinauto, veio: %v", err)
	}
}
