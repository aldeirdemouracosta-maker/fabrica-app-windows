// Package config guarda as configurações do Fábrica num JSON na pasta do usuário.
package config

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"runtime"
	"strconv"
	"strings"
	"sync"
)

// MCPServer é um servidor MCP (ex.: ReVa dentro do Ghidra).
// Use URL para HTTP ("streamable") ou Command/Args para stdio.
type MCPServer struct {
	Name    string   `json:"name"`
	URL     string   `json:"url,omitempty"`
	Command string   `json:"command,omitempty"`
	Args    []string `json:"args,omitempty"`
	// Env: variáveis extras só para este servidor (stdio), ex.: MIDSCENE_MODEL_*.
	Env     map[string]string `json:"env,omitempty"`
	Enabled bool              `json:"enabled"`
}

// Vision é o modelo de visão do robô visual (Midscene.js): olha o print da tela
// e acha o botão pela aparência. Servidor OpenAI-compatível que você hospeda
// (Qwen-VL, UI-TARS…). Vazio = robô visual sem modelo (ele avisa o que falta).
type Vision struct {
	BaseURL string `json:"base_url,omitempty"`
	Model   string `json:"model,omitempty"`
	APIKey  string `json:"api_key,omitempty"`
	Family  string `json:"family,omitempty"` // "qwen3-vl" (padrão), "qwen2.5-vl", "vlm-ui-tars"…
}

// Env traduz para as variáveis que o Midscene lê.
func (v Vision) Env() map[string]string {
	fam := v.Family
	if fam == "" {
		fam = "qwen3-vl"
	}
	key := v.APIKey
	if key == "" {
		key = "local" // servidor local sem chave
	}
	env := map[string]string{"MIDSCENE_MODEL_FAMILY": fam, "MIDSCENE_MODEL_API_KEY": key}
	if v.BaseURL != "" {
		env["MIDSCENE_MODEL_BASE_URL"] = v.BaseURL
	}
	if v.Model != "" {
		env["MIDSCENE_MODEL_NAME"] = v.Model
	}
	// servidor na própria máquina não passa pelo proxy
	env["NO_PROXY"] = "127.0.0.1,localhost"
	env["no_proxy"] = "127.0.0.1,localhost"
	return env
}

// Strix é o modelo de IA da auditoria de segurança (Strix, usestrix/strix). O
// Strix usa nomes de modelo do LiteLLM (ex.: "openai/gpt-5", "anthropic/claude-…",
// "ollama/qwen3-vl"). Modelos locais pequenos (<70B) rendem pouco nessa tarefa.
type Strix struct {
	LLM       string  `json:"llm,omitempty"`        // STRIX_LLM
	APIKey    string  `json:"api_key,omitempty"`    // LLM_API_KEY
	APIBase   string  `json:"api_base,omitempty"`   // LLM_API_BASE (servidor próprio)
	MaxBudget float64 `json:"max_budget,omitempty"` // teto em US$ por varredura (0 = 5)
}

// Env traduz para as variáveis que o Strix lê. roots são as pastas que a
// auditoria pode examinar (as do Fábrica): o servidor recusa qualquer outra.
func (s Strix) Env(roots []string) map[string]string {
	env := map[string]string{"FABRICA_STRIX_ROOTS": strings.Join(roots, string(os.PathListSeparator))}
	if s.LLM != "" {
		env["STRIX_LLM"] = s.LLM
	}
	if s.APIKey != "" {
		env["LLM_API_KEY"] = s.APIKey
	}
	if s.APIBase != "" {
		env["LLM_API_BASE"] = s.APIBase
		env["NO_PROXY"] = "127.0.0.1,localhost"
		env["no_proxy"] = "127.0.0.1,localhost"
	}
	b := s.MaxBudget
	if b <= 0 {
		b = 5
	}
	env["FABRICA_STRIX_MAX_BUDGET"] = strconv.FormatFloat(b, 'f', -1, 64)
	return env
}

type Config struct {
	// IA (servidor OpenAI-compatível: llama-server, LM Studio, Ollama em /v1).
	BaseURL string `json:"base_url"`
	Model   string `json:"model"`             // "auto" = primeiro modelo de GET /models
	APIKey  string `json:"api_key,omitempty"` // chave do servidor "local"/outro, se pedir
	// Provider: "local" (llama.cpp, LM Studio, Ollama…) ou um provedor na nuvem (Providers).
	Provider    string            `json:"provider,omitempty"`
	Keys        map[string]string `json:"keys,omitempty"` // chave de API por provedor
	ContextSize int               `json:"context_size"`
	MaxTokens   int               `json:"max_tokens"`
	Temperature float64           `json:"temperature"`
	TimeoutSec  int               `json:"timeout_sec"`

	// Automação.
	Level       string `json:"level"` // "automatico" | "sugerir"
	MaxSteps    int    `json:"max_steps"`
	GreenMode   bool   `json:"green_mode"`
	OnOpenInit  bool   `json:"on_open_init"`
	AutoFixGate bool   `json:"auto_fix_gates"`
	AutoCommit  bool   `json:"auto_commit"` // commit no git a cada mudança aplicada (projetos com git)
	// NoNativeTools desliga o tool calling nativo da API (usado por padrão quando
	// disponível; se o servidor não aceitar, o Fábrica já cai sozinho para o JSON
	// de sempre — isto aqui é só para quem preferir não tentar).
	NoNativeTools bool `json:"no_native_tools,omitempty"`
	// MaxParallel: quantas tarefas o agente embutido pode rodar ao mesmo tempo,
	// cada uma no seu próprio "git worktree" (cópia isolada do projeto) — só
	// funciona em projetos com git; sem git, o Fábrica sempre roda uma por vez,
	// não importa o valor aqui. 0/1 = o de sempre (uma por vez).
	MaxParallel int `json:"max_parallel,omitempty"`

	// Pastas fora do projeto que você já permitiu (caminho absoluto).
	AllowedDirs []string `json:"allowed_dirs"`

	MCP []MCPServer `json:"mcp"`

	// Vision: modelo de visão do robô visual (servidor "Midscene" em MCP).
	Vision Vision `json:"vision,omitempty"`
	// Strix: modelo de IA da auditoria de segurança (servidor "Strix" em MCP).
	Strix Strix `json:"strix,omitempty"`

	// Disabled: skills (pelo nome) e plugins ("plugin:<nome>") desligados.
	Disabled []string `json:"disabled,omitempty"`

	// Engine: quem faz as tarefas. "" = o agente do Fábrica (com o modelo acima);
	// "claude", "codex", "gemini"… = um agente de terminal instalado no computador.
	Engine string `json:"engine,omitempty"`
	// Assistant: o assistente escolhido (regras e skills que entram em cada tarefa).
	Assistant string `json:"assistant,omitempty"`

	// ProjectsDir: onde os ZIPs importados viram projetos ("" = Documentos\Fabrica\Projetos).
	ProjectsDir string   `json:"projects_dir,omitempty"`
	LastProject string   `json:"last_project,omitempty"`
	Recent      []string `json:"recent_projects,omitempty"` // mais recente primeiro
}

func Default() Config {
	return Config{
		BaseURL:     "http://localhost:8080/v1",
		Model:       "auto",
		ContextSize: 8192,
		MaxTokens:   2048,
		Temperature: 0.2,
		TimeoutSec:  600,
		Level:       "automatico",
		MaxSteps:    25,
		GreenMode:   true,
		OnOpenInit:  true,
		AutoFixGate: true,
		AutoCommit:  true,
		MCP: []MCPServer{
			{Name: "ReVa", URL: "http://localhost:8090/mcp/message"},
			PlaywrightServer(),
		},
	}
}

// Provider é um serviço de IA com API compatível com a da OpenAI.
type Provider struct {
	ID      string `json:"id"`
	Name    string `json:"name"`
	BaseURL string `json:"base_url"`
	KeyURL  string `json:"key_url"` // onde criar a chave
}

// Providers: local primeiro; os demais mandam o código do projeto para a nuvem.
var Providers = []Provider{
	{"local", "Local no seu computador (llama.cpp, LM Studio, Ollama…)", "", ""},
	{"openai", "ChatGPT (OpenAI)", "https://api.openai.com/v1", "https://platform.openai.com/api-keys"},
	{"anthropic", "Claude (Anthropic)", "https://api.anthropic.com/v1", "https://console.anthropic.com/settings/keys"},
	{"gemini", "Gemini (Google)", "https://generativelanguage.googleapis.com/v1beta/openai", "https://aistudio.google.com/apikey"},
	{"xai", "Grok (xAI)", "https://api.x.ai/v1", "https://console.x.ai"},
	{"deepseek", "DeepSeek", "https://api.deepseek.com/v1", "https://platform.deepseek.com/api_keys"},
	{"openrouter", "OpenRouter (vários modelos)", "https://openrouter.ai/api/v1", "https://openrouter.ai/keys"},
	{"groq", "Groq", "https://api.groq.com/openai/v1", "https://console.groq.com/keys"},
	{"mistral", "Mistral", "https://api.mistral.ai/v1", "https://console.mistral.ai/api-keys"},
}

// IsLocal: a IA roda no computador (o código não sai dele).
func (c Config) IsLocal() bool { return c.Provider == "" || c.Provider == "local" }

// Key é a chave de API em uso.
func (c Config) Key() string {
	if c.IsLocal() {
		return c.APIKey
	}
	return c.Keys[c.Provider]
}

// PlaywrightVersion é a versão fixa do robô de tela (servidor MCP da Microsoft).
const PlaywrightVersion = "0.0.83"

// PlaywrightServer é o "robô de tela": abre o navegador e clica como uma pessoa.
// No Windows usa o Edge, que já vem instalado. Precisa do Node.js (npx).
func PlaywrightServer() MCPServer {
	args := []string{"-y", "@playwright/mcp@" + PlaywrightVersion}
	if runtime.GOOS == "windows" {
		args = append(args, "--browser", "msedge")
	}
	return MCPServer{Name: "Navegador", Command: "npx", Args: args}
}

// ProjectsFolder devolve a pasta onde ZIPs importados são descompactados.
func (c Config) ProjectsFolder() string {
	if c.ProjectsDir != "" {
		return c.ProjectsDir
	}
	home, err := os.UserHomeDir()
	if err != nil {
		return filepath.Join(Dir(), "Projetos")
	}
	return filepath.Join(home, "Documents", "Fabrica", "Projetos")
}

// Dir é a pasta de dados: FABRICA_HOME ou %APPDATA%\Fabrica / ~/.config/fabrica.
func Dir() string {
	if d := os.Getenv("FABRICA_HOME"); d != "" {
		return d
	}
	base, err := os.UserConfigDir()
	if err != nil {
		base = "."
	}
	return filepath.Join(base, "Fabrica")
}

type Store struct {
	path string
	mu   sync.Mutex
}

func NewStore(dir string) *Store { return &Store{path: filepath.Join(dir, "config.json")} }

func (s *Store) Load() Config {
	s.mu.Lock()
	defer s.mu.Unlock()
	cfg := Default()
	data, err := os.ReadFile(s.path)
	if err == nil {
		_ = json.Unmarshal(data, &cfg)
	}
	return Normalize(cfg)
}

func (s *Store) Save(cfg Config) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	cfg = Normalize(cfg)
	if err := os.MkdirAll(filepath.Dir(s.path), 0o755); err != nil {
		return err
	}
	data, err := json.MarshalIndent(cfg, "", "  ")
	if err != nil {
		return err
	}
	tmp := s.path + ".tmp"
	if err := os.WriteFile(tmp, data, 0o600); err != nil { // tem chaves de API: só o usuário lê
		return err
	}
	return os.Rename(tmp, s.path)
}

// Normalize corrige valores fora do intervalo.
func Normalize(c Config) Config {
	d := Default()
	if c.BaseURL == "" {
		c.BaseURL = d.BaseURL
	}
	if c.Model == "" {
		c.Model = "auto"
	}
	if c.Level != "automatico" && c.Level != "sugerir" {
		c.Level = "automatico"
	}
	c.MaxSteps = clamp(c.MaxSteps, 5, 60, d.MaxSteps)
	c.ContextSize = clamp(c.ContextSize, 2048, 262144, d.ContextSize)
	c.MaxTokens = clamp(c.MaxTokens, 256, 32768, d.MaxTokens)
	c.TimeoutSec = clamp(c.TimeoutSec, 10, 3600, d.TimeoutSec)
	switch {
	case c.MaxParallel < 1:
		c.MaxParallel = 1
	case c.MaxParallel > 6: // mais que isso sobrecarrega um servidor de IA local
		c.MaxParallel = 6
	}
	// configurações antigas não têm o robô de tela: acrescenta (desligado)
	hasNav := false
	for _, s := range c.MCP {
		hasNav = hasNav || s.Name == "Navegador"
	}
	if !hasNav {
		c.MCP = append(c.MCP, PlaywrightServer())
	}
	return c
}

func clamp(v, lo, hi, def int) int {
	if v == 0 {
		return def
	}
	if v < lo {
		return lo
	}
	if v > hi {
		return hi
	}
	return v
}

var ErrNoProject = errors.New("abra um projeto primeiro")
