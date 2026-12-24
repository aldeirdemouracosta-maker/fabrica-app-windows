package visual

import (
	"context"
	"os/exec"
	"strings"
	"testing"
	"time"

	"fabrica/internal/config"
	"fabrica/internal/mcpx"
)

// Sobe o servidor de verdade (node), confere o protocolo e os erros claros
// quando falta o modelo de visão — sem precisar do Midscene nem de GPU.
func TestServerSpeaksMCPAndExplainsMissingModel(t *testing.T) {
	if _, err := exec.LookPath("node"); err != nil {
		t.Skip("node não disponível")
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
	found := map[string]bool{}
	for _, tl := range m.Tools() {
		if tl.Server == Name {
			found[tl.Name] = true
		}
	}
	if !found["testar_visual"] || !found["verificar_modelo"] {
		t.Fatalf("ferramentas: %v", found)
	}
	_, err = m.Call(ctx, Name+".testar_visual", map[string]any{"url": "http://x", "passos": []string{"clique"}})
	if err == nil || !strings.Contains(err.Error(), "modelo de visão") {
		t.Fatalf("esperava erro citando o modelo de visão, veio: %v", err)
	}
	_, err = m.Call(ctx, Name+".testar_visual", map[string]any{"url": "http://x"})
	if err == nil || !strings.Contains(err.Error(), "passo") {
		t.Fatalf("esperava erro pedindo passos, veio: %v", err)
	}
}

func TestVisionEnv(t *testing.T) {
	e := config.Vision{BaseURL: "http://127.0.0.1:8000/v1", Model: "qwen3-vl-8b"}.Env()
	if e["MIDSCENE_MODEL_FAMILY"] != "qwen3-vl" || e["MIDSCENE_MODEL_API_KEY"] != "local" ||
		e["MIDSCENE_MODEL_NAME"] != "qwen3-vl-8b" || e["MIDSCENE_MODEL_BASE_URL"] == "" {
		t.Fatalf("env: %v", e)
	}
}
