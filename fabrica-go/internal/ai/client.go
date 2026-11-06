// Package ai conversa com um servidor OpenAI-compatível (llama-server, LM Studio,
// Ollama em /v1). Suporta saída restrita por JSON schema, com nova tentativa sem
// schema quando o servidor não aceita, e streaming para o chat.
package ai

import (
	"bufio"
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"strings"
	"sync"
	"time"
)

type Message struct {
	Role    string `json:"role"`
	Content string `json:"content"`
}

type Options struct {
	BaseURL     string
	Model       string
	APIKey      string
	MaxTokens   int
	Temperature float64
	Timeout     time.Duration
}

type Client struct {
	opt  Options
	http *http.Client

	mu       sync.Mutex
	resolved string // modelo descoberto quando Model == "auto"
}

func New(opt Options) *Client {
	if opt.Timeout == 0 {
		opt.Timeout = 10 * time.Minute
	}
	opt.BaseURL = strings.TrimRight(opt.BaseURL, "/")
	return &Client{opt: opt, http: &http.Client{Timeout: opt.Timeout}}
}

// ErrUnavailable explica em português que o servidor não respondeu.
type ErrUnavailable struct{ URL string }

func (e ErrUnavailable) Error() string {
	return fmt.Sprintf("não consegui falar com a IA em %s — o servidor (llama-server, LM Studio ou Ollama) está aberto?", e.URL)
}

func (c *Client) do(ctx context.Context, method, path string, body any) (*http.Response, error) {
	var rd io.Reader
	if body != nil {
		b, err := json.Marshal(body)
		if err != nil {
			return nil, err
		}
		rd = bytes.NewReader(b)
	}
	req, err := http.NewRequestWithContext(ctx, method, c.opt.BaseURL+path, rd)
	if err != nil {
		return nil, err
	}
	req.Header.Set("Content-Type", "application/json")
	if c.opt.APIKey != "" {
		req.Header.Set("Authorization", "Bearer "+c.opt.APIKey)
		if isAnthropic(c.opt.BaseURL) {
			// a Anthropic aceita o formato da OpenAI, mas /models pede estes cabeçalhos
			req.Header.Set("x-api-key", c.opt.APIKey)
			req.Header.Set("anthropic-version", "2023-06-01")
		}
	}
	resp, err := c.http.Do(req)
	if err != nil {
		var ne net.Error
		if errors.As(err, &ne) || strings.Contains(err.Error(), "connection refused") {
			if ctx.Err() != nil {
				return nil, ctx.Err()
			}
			return nil, ErrUnavailable{c.opt.BaseURL}
		}
		return nil, err
	}
	return resp, nil
}

// Models lista os modelos do servidor (GET /models).
func (c *Client) Models(ctx context.Context) ([]string, error) {
	resp, err := c.do(ctx, http.MethodGet, "/models", nil)
	if err != nil {
		return nil, err
	}
	defer resp.Body.Close()
	var out struct {
		Data []struct {
			ID string `json:"id"`
		} `json:"data"`
	}
	if err := json.NewDecoder(resp.Body).Decode(&out); err != nil {
		return nil, errors.New("o servidor de IA respondeu algo inesperado em /models")
	}
	ids := make([]string, 0, len(out.Data))
	for _, d := range out.Data {
		ids = append(ids, d.ID)
	}
	return ids, nil
}

// Model devolve o modelo configurado ou, com "auto", o primeiro de GET /models.
func (c *Client) Model(ctx context.Context) (string, error) {
	if c.opt.Model != "" && c.opt.Model != "auto" {
		return c.opt.Model, nil
	}
	c.mu.Lock()
	defer c.mu.Unlock()
	if c.resolved != "" {
		return c.resolved, nil
	}
	resp, err := c.do(ctx, http.MethodGet, "/models", nil)
	if err != nil {
		return "", err
	}
	defer resp.Body.Close()
	var out struct {
		Data []struct {
			ID string `json:"id"`
		} `json:"data"`
	}
	if err := json.NewDecoder(resp.Body).Decode(&out); err != nil || len(out.Data) == 0 {
		return "", errors.New("o servidor de IA não informou nenhum modelo carregado")
	}
	ids := make([]string, len(out.Data))
	for i, d := range out.Data {
		ids[i] = d.ID
	}
	c.resolved = PickModel(ids)
	return c.resolved, nil
}

// Health verifica se o servidor responde.
func (c *Client) Health(ctx context.Context) error {
	_, err := c.Model(ctx)
	return err
}

func (c *Client) payload(ctx context.Context, msgs []Message, stream bool) (map[string]any, error) {
	model, err := c.Model(ctx)
	if err != nil {
		return nil, err
	}
	p := map[string]any{
		"model":       model,
		"messages":    msgs,
		"temperature": c.opt.Temperature,
		"stream":      stream,
	}
	if c.opt.MaxTokens > 0 {
		p["max_tokens"] = c.opt.MaxTokens
	}
	return p, nil
}

// Chat devolve a resposta inteira. Com schema, pede JSON restrito; se o servidor
// recusar (400/422/500/501), tenta de novo sem o schema.
func (c *Client) Chat(ctx context.Context, msgs []Message, schema map[string]any) (string, error) {
	return c.ChatProgress(ctx, msgs, schema, nil)
}

// ChatProgress é o Chat com streaming: onToken recebe cada pedaço (para mostrar
// "gerando… N tokens" enquanto o modelo local pensa). onToken pode ser nil.
func (c *Client) ChatProgress(ctx context.Context, msgs []Message, schema map[string]any, onToken func(string)) (string, error) {
	p, err := c.payload(ctx, msgs, onToken != nil)
	if err != nil {
		return "", err
	}
	if schema != nil {
		p["response_format"] = map[string]any{
			"type": "json_schema",
			"json_schema": map[string]any{
				"name": "resposta", "strict": true, "schema": schema,
			},
		}
	}
	resp, err := c.do(ctx, http.MethodPost, "/chat/completions", p)
	if err != nil {
		return "", err
	}
	if schema != nil && isSchemaRefusal(resp.StatusCode) {
		resp.Body.Close()
		delete(p, "response_format")
		if resp, err = c.do(ctx, http.MethodPost, "/chat/completions", p); err != nil {
			return "", err
		}
	}
	return readAnswer(ctx, resp, onToken)
}

func isSchemaRefusal(code int) bool {
	return code == 400 || code == 422 || code == 500 || code == 501
}

// Stream manda cada pedaço para onToken e devolve o texto completo.
func (c *Client) Stream(ctx context.Context, msgs []Message, onToken func(string)) (string, error) {
	return c.ChatProgress(ctx, msgs, nil, onToken)
}

// readAnswer lê a resposta inteira (JSON) ou em pedaços (SSE).
func readAnswer(ctx context.Context, resp *http.Response, onToken func(string)) (string, error) {
	defer resp.Body.Close()
	if resp.StatusCode >= 300 {
		b, _ := io.ReadAll(io.LimitReader(resp.Body, 2000))
		return "", fmt.Errorf("a IA respondeu com erro %d: %s", resp.StatusCode, strings.TrimSpace(string(b)))
	}
	if !strings.Contains(resp.Header.Get("Content-Type"), "event-stream") {
		var out struct {
			Choices []struct {
				Message Message `json:"message"`
			} `json:"choices"`
		}
		if err := json.NewDecoder(resp.Body).Decode(&out); err != nil {
			return "", fmt.Errorf("resposta da IA ilegível: %w", err)
		}
		if len(out.Choices) == 0 {
			return "", errors.New("a IA não devolveu resposta")
		}
		text := out.Choices[0].Message.Content
		if onToken != nil {
			onToken(text)
		}
		return text, nil
	}
	var full strings.Builder
	sc := bufio.NewScanner(resp.Body)
	sc.Buffer(make([]byte, 64*1024), 4*1024*1024)
	for sc.Scan() {
		line := strings.TrimSpace(sc.Text())
		if !strings.HasPrefix(line, "data:") {
			continue
		}
		data := strings.TrimSpace(strings.TrimPrefix(line, "data:"))
		if data == "[DONE]" {
			break
		}
		var chunk struct {
			Choices []struct {
				Delta Message `json:"delta"`
			} `json:"choices"`
		}
		if json.Unmarshal([]byte(data), &chunk) != nil || len(chunk.Choices) == 0 {
			continue
		}
		if piece := chunk.Choices[0].Delta.Content; piece != "" {
			full.WriteString(piece)
			if onToken != nil {
				onToken(piece)
			}
		}
	}
	if err := sc.Err(); err != nil && ctx.Err() == nil {
		return full.String(), err
	}
	return full.String(), ctx.Err()
}

func isAnthropic(baseURL string) bool { return strings.Contains(baseURL, "anthropic.com") }

// PickModel escolhe, entre os modelos do servidor, o melhor para o agente de
// código: prefere "coder"/"instruct" e evita modelos especializados que não
// seguem instruções (decompilação, embeddings, rerank, visão).
func PickModel(ids []string) string {
	best, bestScore := ids[0], -1000
	for i, id := range ids {
		l := strings.ToLower(id)
		score := -i // empate: o primeiro da lista
		for _, w := range []string{"coder", "code", "devstral", "qwen", "instruct", "deepseek", "gpt", "llama",
			"claude", "sonnet", "gemini", "grok", "mistral", "codestral", "glm", "kimi", "minimax", "yi-", "hermes"} {
			if strings.Contains(l, w) {
				score += 100
			}
		}
		for _, w := range []string{"decompile", "embed", "rerank", "bge", "nomic", "vision", "whisper", "clip",
			"tts", "audio", "realtime", "transcribe", "dall-e", "image", "moderation", "search", "guard"} {
			if strings.Contains(l, w) {
				score -= 1000
			}
		}
		if score > bestScore {
			best, bestScore = id, score
		}
	}
	return best
}
