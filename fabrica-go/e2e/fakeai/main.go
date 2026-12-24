// fakeai: servidor de IA falso (OpenAI-compatível) para o teste de ponta a
// ponta. Responde com passos roteirizados conforme o objetivo do pedido.
package main

import (
	"encoding/json"
	"flag"
	"log"
	"net/http"
	"regexp"
	"strings"
	"time"
)

type step map[string]any

var scripts = []struct {
	match string
	slow  bool
	steps []step
}{
	{match: "AGENTS.md", steps: []step{
		{"thought": "criar", "action": "write_file", "path": "AGENTS.md", "content": "# AGENTS.md\n\nCalculadora em Go. Testes: go test ./...\n"},
		{"thought": "pronto", "action": "finish", "summary": "AGENTS.md criado"},
	}},
	{match: "comentário", steps: []step{
		{"thought": "ler", "action": "read_file", "path": "calc.go"},
		{"thought": "comentar", "action": "edit_file", "path": "calc.go", "old": "func Add", "new": "// Add soma dois números.\nfunc Add"},
		{"thought": "testar", "action": "run_gates"},
		{"thought": "pronto", "action": "finish", "summary": "comentário adicionado em Add"},
	}},
	{match: "instale", steps: []step{
		{"thought": "instalar", "action": "run_command", "command": "echo instalado-ok"},
		{"thought": "pronto", "action": "finish", "summary": "dependências instaladas"},
	}},
	{match: "Sub", steps: []step{
		{"thought": "ler", "action": "read_file", "path": "calc.go"},
		{"thought": "acrescentar", "action": "edit_file", "path": "calc.go", "old": "", "new": "\nfunc Sub(a, b int) int { return a - b }\n"},
		{"thought": "testar", "action": "run_gates"},
		{"thought": "pronto", "action": "finish", "summary": "Sub adicionada"},
	}},
	{match: "devagar", slow: true, steps: []step{
		{"thought": "ler", "action": "read_file", "path": "calc.go"},
		{"thought": "ler de novo", "action": "list_files", "path": "."},
		{"thought": "pronto", "action": "finish", "summary": "não deveria chegar aqui"},
	}},
}

var passo = regexp.MustCompile(`(?m)^Passo \d+:`)

func main() {
	addr := flag.String("addr", "127.0.0.1:18080", "endereço")
	flag.Parse()
	http.HandleFunc("/v1/models", func(w http.ResponseWriter, r *http.Request) {
		w.Write([]byte(`{"data":[{"id":"llm4decompile-cpu:latest"},{"id":"qwen2.5-coder:7b"}]}`))
	})
	http.HandleFunc("/v1/chat/completions", func(w http.ResponseWriter, r *http.Request) {
		var req struct {
			Messages []struct{ Content string } `json:"messages"`
			Stream   bool                       `json:"stream"`
			Format   any                        `json:"response_format"`
		}
		json.NewDecoder(r.Body).Decode(&req)
		user := req.Messages[len(req.Messages)-1].Content
		content := "Este projeto é uma calculadora em Go, com testes."
		if req.Format != nil {
			content = `{"thought":"nada","action":"finish","summary":"nada a fazer"}`
			goal, _, _ := strings.Cut(user, "\n")
			if _, after, ok := strings.Cut(user, "PEDIDO ATUAL: "); ok { // pedido com conversa anterior
				goal, _, _ = strings.Cut(after, "\n")
			}
			for _, s := range scripts {
				if strings.Contains(goal, s.match) {
					i := min(len(passo.FindAllString(user, -1)), len(s.steps)-1)
					b, _ := json.Marshal(s.steps[i])
					content = string(b)
					if s.slow {
						time.Sleep(4 * time.Second)
					}
					break
				}
			}
		}
		if !req.Stream {
			json.NewEncoder(w).Encode(map[string]any{"choices": []any{map[string]any{"message": map[string]any{"role": "assistant", "content": content}}}})
			return
		}
		w.Header().Set("Content-Type", "text/event-stream")
		fl, _ := w.(http.Flusher)
		for _, piece := range strings.SplitAfter(content, "") {
			b, _ := json.Marshal(map[string]any{"choices": []any{map[string]any{"delta": map[string]any{"content": piece}}}})
			w.Write([]byte("data: " + string(b) + "\n\n"))
			if fl != nil {
				fl.Flush()
			}
		}
		w.Write([]byte("data: [DONE]\n\n"))
	})
	log.Fatal(http.ListenAndServe(*addr, nil))
}
