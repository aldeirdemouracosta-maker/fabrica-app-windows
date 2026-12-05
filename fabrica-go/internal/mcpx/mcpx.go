// Package mcpx conecta o Fábrica a servidores MCP (ex.: ReVa no Ghidra) e
// expõe as ferramentas deles para o agente.
package mcpx

import (
	"context"
	"encoding/json"
	"fmt"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"runtime"
	"sort"
	"strings"
	"sync"
	"time"

	"github.com/modelcontextprotocol/go-sdk/mcp"

	"fabrica/internal/config"
)

type Tool struct {
	Server      string `json:"server"`
	Name        string `json:"name"`
	Description string `json:"description"`
	Params      string `json:"params"` // resumo dos parâmetros para o prompt
}

// FullName é como o agente chama a ferramenta: "ReVa.decompile_function".
func (t Tool) FullName() string { return t.Server + "." + t.Name }

type conn struct {
	session *mcp.ClientSession
	tools   []Tool
	dir     string // pasta de trabalho (servidores por comando)
}

type Status struct {
	Name      string `json:"name"`
	Connected bool   `json:"connected"`
	Tools     int    `json:"tools"`
	Error     string `json:"error,omitempty"`
}

type Manager struct {
	// WorkDir: pasta de trabalho dos servidores por comando (cada um numa
	// subpasta), para que arquivos que eles criam não sujem outras pastas.
	WorkDir string

	mu     sync.Mutex
	conns  map[string]*conn
	status map[string]Status
}

func NewManager() *Manager {
	return &Manager{conns: map[string]*conn{}, status: map[string]Status{}}
}

// Connect liga os servidores ativos. Erros ficam no Status (o Fábrica segue sem eles).
func (m *Manager) Connect(ctx context.Context, servers []config.MCPServer) {
	m.CloseAll()
	for _, s := range servers {
		if !s.Enabled {
			continue
		}
		st := Status{Name: s.Name}
		c, err := m.dial(ctx, s)
		if err != nil {
			st.Error = friendly(s, err)
		} else {
			st.Connected, st.Tools = true, len(c.tools)
			m.mu.Lock()
			m.conns[s.Name] = c
			m.mu.Unlock()
		}
		m.mu.Lock()
		m.status[s.Name] = st
		m.mu.Unlock()
	}
}

// windowsCmd: no Windows, npx/npm são arquivos .cmd que o Go não acha sozinho.
func windowsCmd(name string) string {
	if runtime.GOOS == "windows" && (name == "npx" || name == "npm") {
		return name + ".cmd"
	}
	return name
}

func friendly(s config.MCPServer, err error) string {
	if s.Name == "Navegador" {
		if _, lookErr := exec.LookPath(windowsCmd(s.Command)); lookErr != nil {
			return "o robô de tela precisa do Node.js: instale em https://nodejs.org (versão LTS) e reabra o Fábrica"
		}
		return fmt.Sprintf("o robô de tela não iniciou (a primeira vez baixa o Playwright e pode demorar): %v", err)
	}
	if s.URL != "" {
		return fmt.Sprintf("não conectou em %s (o Ghidra está aberto com o ReVa ativo e um projeto aberto?): %v", s.URL, err)
	}
	return fmt.Sprintf("não iniciou %s: %v", s.Command, err)
}

func (m *Manager) dial(ctx context.Context, s config.MCPServer) (*conn, error) {
	dir := ""
	timeout := 15 * time.Second
	if s.Command != "" {
		timeout = 3 * time.Minute // npx baixa o pacote na primeira vez
	}
	ctx, cancel := context.WithTimeout(ctx, timeout)
	defer cancel()
	var t mcp.Transport
	switch {
	case s.URL != "":
		t = &mcp.StreamableClientTransport{Endpoint: s.URL, HTTPClient: &http.Client{Timeout: 5 * time.Minute}, MaxRetries: 1, DisableStandaloneSSE: true}
	case s.Command != "":
		cmd := exec.Command(windowsCmd(s.Command), s.Args...)
		if m.WorkDir != "" {
			dir = filepath.Join(m.WorkDir, s.Name)
			if err := os.MkdirAll(dir, 0o755); err == nil {
				cmd.Dir = dir
			}
		}
		if len(s.Env) > 0 {
			cmd.Env = os.Environ()
			for k, v := range s.Env {
				cmd.Env = append(cmd.Env, k+"="+v)
			}
		}
		hideConsole(cmd)
		t = &mcp.CommandTransport{Command: cmd}
	default:
		return nil, fmt.Errorf("servidor sem url nem comando")
	}
	client := mcp.NewClient(&mcp.Implementation{Name: "fabrica", Version: "3.0"}, nil)
	session, err := client.Connect(ctx, t, nil)
	if err != nil {
		return nil, err
	}
	res, err := session.ListTools(ctx, nil)
	if err != nil {
		session.Close()
		return nil, err
	}
	c := &conn{session: session, dir: dir}
	for _, tl := range res.Tools {
		c.tools = append(c.tools, Tool{
			Server: s.Name, Name: tl.Name,
			Description: shorten(tl.Description, 160),
			Params:      params(tl.InputSchema),
		})
	}
	sort.Slice(c.tools, func(i, j int) bool { return c.tools[i].Name < c.tools[j].Name })
	return c, nil
}

func shorten(s string, n int) string {
	s = strings.Join(strings.Fields(s), " ")
	if len(s) > n {
		return s[:n] + "…"
	}
	return s
}

// params resume o schema de entrada como "nome*: tipo, outro: tipo".
func params(schema any) string {
	b, err := json.Marshal(schema)
	if err != nil {
		return ""
	}
	var s struct {
		Properties map[string]struct {
			Type any `json:"type"`
		} `json:"properties"`
		Required []string `json:"required"`
	}
	if json.Unmarshal(b, &s) != nil {
		return ""
	}
	req := map[string]bool{}
	for _, r := range s.Required {
		req[r] = true
	}
	var names []string
	for n := range s.Properties {
		names = append(names, n)
	}
	sort.Strings(names)
	var parts []string
	for _, n := range names {
		mark := ""
		if req[n] {
			mark = "*"
		}
		parts = append(parts, fmt.Sprintf("%s%s: %v", n, mark, s.Properties[n].Type))
	}
	return strings.Join(parts, ", ")
}

func (m *Manager) Tools() []Tool {
	m.mu.Lock()
	defer m.mu.Unlock()
	var out []Tool
	for _, c := range m.conns {
		out = append(out, c.tools...)
	}
	sort.Slice(out, func(i, j int) bool { return out[i].FullName() < out[j].FullName() })
	return out
}

func (m *Manager) Status() []Status {
	m.mu.Lock()
	defer m.mu.Unlock()
	var out []Status
	for _, s := range m.status {
		out = append(out, s)
	}
	sort.Slice(out, func(i, j int) bool { return out[i].Name < out[j].Name })
	return out
}

// Call executa "Servidor.ferramenta" com os argumentos e devolve o texto do resultado.
func (m *Manager) Call(ctx context.Context, full string, args map[string]any) (string, error) {
	server, name, ok := strings.Cut(full, ".")
	if !ok {
		return "", fmt.Errorf("use o nome completo da ferramenta, ex.: ReVa.%s", full)
	}
	m.mu.Lock()
	c := m.conns[server]
	m.mu.Unlock()
	if c == nil {
		return "", fmt.Errorf("servidor MCP %q não está conectado", server)
	}
	res, err := c.session.CallTool(ctx, &mcp.CallToolParams{Name: name, Arguments: args})
	if err != nil {
		return "", err
	}
	var sb strings.Builder
	for _, ct := range res.Content {
		if tc, ok := ct.(*mcp.TextContent); ok {
			sb.WriteString(tc.Text)
			sb.WriteString("\n")
		}
	}
	if sb.Len() == 0 && res.StructuredContent != nil {
		b, _ := json.MarshalIndent(res.StructuredContent, "", " ")
		sb.Write(b)
	}
	text := inlineFiles(strings.TrimSpace(sb.String()), c.dir)
	if res.IsError {
		return "", fmt.Errorf("%s", text)
	}
	return text, nil
}

var fileLink = regexp.MustCompile(`\[(Snapshot|Console|Network)[^\]]*\]\(([^)\s]+\.(?:yml|yaml|log|txt|md))\)`)

// inlineFiles: o robô de tela (Playwright) às vezes responde com um link para
// um arquivo em vez do conteúdo; a IA precisa ver o conteúdo.
func inlineFiles(text, dir string) string {
	return fileLink.ReplaceAllStringFunc(text, func(link string) string {
		m := fileLink.FindStringSubmatch(link)
		p := m[2]
		if !filepath.IsAbs(p) {
			if dir == "" {
				return link
			}
			p = filepath.Join(dir, filepath.FromSlash(p))
		}
		b, err := os.ReadFile(p)
		if err != nil {
			return link
		}
		body := string(b)
		if len(body) > 6000 {
			body = body[:6000] + "\n[…]"
		}
		return m[1] + ":\n```\n" + strings.TrimRight(body, "\n") + "\n```"
	})
}

func (m *Manager) CloseAll() {
	m.mu.Lock()
	defer m.mu.Unlock()
	for _, c := range m.conns {
		c.session.Close()
	}
	m.conns = map[string]*conn{}
	m.status = map[string]Status{}
}
