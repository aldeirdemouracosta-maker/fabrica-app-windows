package ai

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"strings"
)

// Tool é uma função que o modelo pode "chamar" nativamente (tool calling da
// API OpenAI-compatível), em vez de responder um JSON livre no texto.
type Tool struct {
	Name        string
	Description string
	Parameters  map[string]any // JSON schema dos argumentos
}

// ToolCall é a chamada que o modelo escolheu fazer.
type ToolCall struct {
	Name string
	Args json.RawMessage
}

func (t Tool) spec() map[string]any {
	params := t.Parameters
	if params == nil {
		params = map[string]any{"type": "object", "properties": map[string]any{}}
	}
	return map[string]any{
		"type": "function",
		"function": map[string]any{
			"name": t.Name, "description": t.Description, "parameters": params,
		},
	}
}

// ChatTools pede ao modelo que escolha uma ferramenta (tool calling nativo),
// sem streaming. Três resultados possíveis:
//   - ok=true: o modelo chamou uma ferramenta (call preenchido).
//   - ok=false, err=nil: o servidor respondeu, mas não chamou nenhuma (texto solto
//     em text) — ou recusou o campo "tools" e a nova tentativa sem ele também não
//     chamou nenhuma. Quem chamou decide o que fazer (normalmente: cair para o
//     caminho de sempre, com JSON schema).
//   - err != nil: falha de verdade (rede, resposta ilegível).
func (c *Client) ChatTools(ctx context.Context, msgs []Message, tools []Tool) (call ToolCall, ok bool, text string, err error) {
	p, err := c.payload(ctx, msgs, false)
	if err != nil {
		return ToolCall{}, false, "", err
	}
	specs := make([]map[string]any, len(tools))
	for i, t := range tools {
		specs[i] = t.spec()
	}
	p["tools"] = specs
	p["tool_choice"] = "required"
	resp, err := c.do(ctx, http.MethodPost, "/chat/completions", p)
	if err != nil {
		return ToolCall{}, false, "", err
	}
	if isSchemaRefusal(resp.StatusCode) { // o servidor não entende "tools": tenta de novo sem
		resp.Body.Close()
		delete(p, "tools")
		delete(p, "tool_choice")
		if resp, err = c.do(ctx, http.MethodPost, "/chat/completions", p); err != nil {
			return ToolCall{}, false, "", err
		}
	}
	defer resp.Body.Close()
	if resp.StatusCode >= 300 {
		b, _ := io.ReadAll(io.LimitReader(resp.Body, 2000))
		return ToolCall{}, false, "", fmt.Errorf("a IA respondeu com erro %d: %s", resp.StatusCode, strings.TrimSpace(string(b)))
	}
	var out struct {
		Choices []struct {
			Message struct {
				Content   string `json:"content"`
				ToolCalls []struct {
					Function struct {
						Name      string `json:"name"`
						Arguments string `json:"arguments"`
					} `json:"function"`
				} `json:"tool_calls"`
			} `json:"message"`
		} `json:"choices"`
	}
	if err := json.NewDecoder(resp.Body).Decode(&out); err != nil {
		return ToolCall{}, false, "", fmt.Errorf("resposta da IA ilegível: %w", err)
	}
	if len(out.Choices) == 0 {
		return ToolCall{}, false, "", errors.New("a IA não devolveu resposta")
	}
	m := out.Choices[0].Message
	if len(m.ToolCalls) == 0 {
		return ToolCall{}, false, m.Content, nil
	}
	tc := m.ToolCalls[0]
	return ToolCall{Name: tc.Function.Name, Args: json.RawMessage(tc.Function.Arguments)}, true, "", nil
}
