package desklinux

import (
	"context"
	"os/exec"
	"strings"
	"testing"
	"time"

	"fabrica/internal/config"
	"fabrica/internal/mcpx"
)

// TestServerSpeaksMCP sobe o servidor de desktop Linux (via python3) e confere
// que o cliente MCP do Fábrica conecta, lista as ferramentas e chama uma delas.
// Sem dogtail/AT-SPI (ex.: no CI headless), as ferramentas respondem um erro
// claro — valida o protocolo de ponta a ponta mesmo sem ambiente gráfico.
func TestServerSpeaksMCP(t *testing.T) {
	if _, err := exec.LookPath("python3"); err != nil {
		t.Skip("python3 não disponível")
	}
	path, err := Materialize(t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	srv := Server(path)
	srv.Enabled = true

	m := mcpx.NewManager()
	defer m.CloseAll()
	ctx, cancel := context.WithTimeout(context.Background(), 30*time.Second)
	defer cancel()
	m.Connect(ctx, []config.MCPServer{srv})

	want := map[string]bool{"abrir": false, "arvore": false, "clicar": false, "digitar": false, "print": false, "fechar": false}
	for _, tl := range m.Tools() {
		if tl.Server == Name {
			want[tl.Name] = true
		}
	}
	for name, found := range want {
		if !found {
			t.Fatalf("ferramenta %q não apareceu", name)
		}
	}

	_, err = m.Call(ctx, Name+".abrir", map[string]any{"app": "qualquer"})
	if err == nil {
		t.Fatal("esperava erro sem dogtail")
	}
	if !strings.Contains(err.Error(), "dogtail") {
		t.Fatalf("erro deveria citar dogtail, veio: %v", err)
	}
}
