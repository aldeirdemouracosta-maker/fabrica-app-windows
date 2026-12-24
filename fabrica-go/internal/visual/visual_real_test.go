package visual

import (
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"strings"
	"sync"
	"testing"
	"time"

	"fabrica/internal/config"
	"fabrica/internal/mcpx"
)

const page = `<!doctype html><meta charset=utf-8><body style="margin:0">
<button id=b style="position:absolute;left:300px;top:200px;width:200px;height:60px;font-size:24px"
 onclick="fetch('/clicked')">Entrar</button></body>`

// TestRealMidscene roda o Midscene de verdade (CLI + Chrome) contra um modelo de
// visão falso que "enxerga" o botão: prova a cadeia Fábrica → MCP → Midscene →
// navegador → clique, e que uma checagem falsa reprova. Só com
// FABRICA_REAL_MIDSCENE=1 (precisa do CLI do Midscene e de um Chrome).
// FABRICA_MIDSCENE_BIN = pasta do binário "midscene"; PUPPETEER_EXECUTABLE_PATH = Chrome.
func TestRealMidscene(t *testing.T) {
	if os.Getenv("FABRICA_REAL_MIDSCENE") == "" {
		t.Skip("defina FABRICA_REAL_MIDSCENE=1 (e FABRICA_MIDSCENE_BIN)")
	}
	if _, err := exec.LookPath("node"); err != nil {
		t.Skip("node não disponível")
	}
	var mu sync.Mutex
	clicked, acted, truthy := 0, false, true
	site := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path == "/clicked" {
			mu.Lock()
			clicked++
			mu.Unlock()
			w.WriteHeader(204)
			return
		}
		if r.URL.Path != "/" {
			w.WriteHeader(204)
			return
		}
		fmt.Fprint(w, page)
	}))
	defer site.Close()
	// modelo de visão falso: 1º pedido de ação = clicar no botão; depois, concluir;
	// perguntas de verificação respondem conforme `truthy`.
	vlm := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Method == "GET" {
			io.WriteString(w, `{"data":[{"id":"fake-vl"}]}`)
			return
		}
		raw, _ := io.ReadAll(r.Body)
		var body struct {
			Messages []struct {
				Content json.RawMessage `json:"content"`
			} `json:"messages"`
		}
		json.Unmarshal(raw, &body)
		all := string(raw)
		mu.Lock()
		var reply string
		switch {
		case strings.Contains(all, "expert to manipulate the UI") && !acted:
			acted = true
			reply = "<thought>clicar</thought>\n<action-type>Tap</action-type>\n<action-param-json>\n" +
				`{"locate":{"prompt":"botão Entrar","bbox_2d":[208,250,347,325]}}` + "\n</action-param-json>"
		case strings.Contains(all, "expert to manipulate the UI"):
			reply = `<complete success="true">feito</complete>`
		default:
			reply = fmt.Sprintf("<thought>olhei</thought>\n<data-json>\n{\"StatementIsTruthy\": %v}\n</data-json>", truthy)
		}
		mu.Unlock()
		out, _ := json.Marshal(map[string]any{"id": "x", "object": "chat.completion", "model": "fake-vl",
			"choices": []any{map[string]any{"index": 0, "finish_reason": "stop", "message": map[string]any{"role": "assistant", "content": reply}}},
			"usage":   map[string]int{"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}})
		w.Header().Set("Content-Type", "application/json")
		w.Write(out)
	}))
	defer vlm.Close()

	path, err := Materialize(t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	srv := Server(path)
	srv.Enabled = true
	srv.Env = config.Vision{BaseURL: vlm.URL + "/v1", Model: "fake-vl"}.Env()
	if bin := os.Getenv("FABRICA_MIDSCENE_BIN"); bin != "" {
		srv.Env["PATH"] = bin + string(os.PathListSeparator) + os.Getenv("PATH")
	}
	m := mcpx.NewManager()
	defer m.CloseAll()
	ctx, cancel := context.WithTimeout(context.Background(), 4*time.Minute)
	defer cancel()
	m.Connect(ctx, []config.MCPServer{srv})

	args := map[string]any{"url": site.URL + "/", "passos": []string{"clique no botão Entrar"},
		"verificar": []string{"existe um botão Entrar"}, "largura": 1440, "altura": 800, "tempo_s": 120}
	out, err := m.Call(ctx, Name+".testar_visual", args)
	if err != nil || !strings.HasPrefix(out, "PASSOU") {
		t.Fatalf("esperava PASSOU; err=%v out=%s", err, out)
	}
	mu.Lock()
	if clicked != 1 {
		t.Fatalf("o botão deveria ter sido clicado 1 vez, foi %d", clicked)
	}
	acted, truthy = false, false
	mu.Unlock()

	// agora o modelo diz que a afirmação é falsa: o teste tem de FALHAR (e dizer qual checagem)
	args["verificar"] = []string{"aparece a mensagem Bem-vindo"}
	out, err = m.Call(ctx, Name+".testar_visual", args)
	if err == nil && !strings.HasPrefix(out, "FALHOU") {
		t.Fatalf("esperava FALHOU; out=%s", out)
	}
	if err != nil {
		out = err.Error()
	}
	if !strings.Contains(out, "FALHOU") && !strings.Contains(out, "Bem-vindo") {
		t.Fatalf("a falha deveria citar a checagem: %s", out)
	}
}
