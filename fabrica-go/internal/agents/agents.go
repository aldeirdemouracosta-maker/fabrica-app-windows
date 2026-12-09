// Package agents roda agentes de programação de terminal já instalados no
// computador (Claude Code, Codex, Gemini CLI, Qwen Code, OpenCode, Aider) como
// "motor" de uma tarefa do Fábrica, como o modo multiagente do AionUi.
//
// O agente trabalha no projeto real; o Fábrica tira uma foto dos arquivos antes,
// compara depois e devolve o disco ao estado anterior. As mudanças então seguem o
// caminho de sempre: testes, aplicar (com checkpoint para desfazer) ou revisar.
package agents

import (
	"bufio"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"strings"
	"time"
)

// Agent descreve um agente de terminal e como chamá-lo sem interação.
// Em Args, {prompt} é trocado pelo pedido.
type Agent struct {
	ID      string   `json:"id"`
	Name    string   `json:"name"`
	Bin     string   `json:"bin"`
	Args    []string `json:"args"`
	Install string   `json:"install"` // como instalar (mostrado nos Ajustes)
	Format  string   `json:"-"`       // "claude-json" ou "" (texto)
	Path    string   `json:"path,omitempty"`
	Found   bool     `json:"found"`
	// Env: variáveis extras (NOME=valor) para o processo do agente.
	Env []string `json:"-"`
	// Vars: valores que trocam {nome} em Args (além de {prompt}), para agentes que
	// precisam do endereço/modelo do servidor de IA local dos Ajustes.
	Vars map[string]string `json:"-"`
}

// Known: os agentes que o Fábrica sabe chamar. Todos rodam com permissão para
// editar arquivos (o Fábrica desfaz e revisa depois), não para tudo.
var Known = []Agent{
	{ID: "claude", Name: "Claude Code", Bin: "claude", Format: "claude-json",
		Args:    []string{"-p", "{prompt}", "--output-format", "stream-json", "--verbose", "--permission-mode", "acceptEdits"},
		Install: "npm install -g @anthropic-ai/claude-code"},
	{ID: "codex", Name: "Codex (OpenAI)", Bin: "codex",
		Args:    []string{"exec", "--full-auto", "--skip-git-repo-check", "{prompt}"},
		Install: "npm install -g @openai/codex"},
	{ID: "gemini", Name: "Gemini CLI", Bin: "gemini",
		Args:    []string{"--approval-mode", "auto_edit", "-p", "{prompt}"},
		Install: "npm install -g @google/gemini-cli"},
	{ID: "qwen", Name: "Qwen Code", Bin: "qwen",
		// o Qwen Code usa "auto-edit" (com hífen); "auto_edit" é recusado
		Args:    []string{"--approval-mode", "auto-edit", "-p", "{prompt}"},
		Install: "npm install -g @qwen-code/qwen-code"},
	{ID: "opencode", Name: "OpenCode", Bin: "opencode",
		Args:    []string{"run", "{prompt}"},
		Install: "npm install -g opencode-ai"},
	{ID: "aider", Name: "Aider", Bin: "aider",
		Args:    []string{"--message", "{prompt}", "--yes-always", "--no-auto-commits", "--no-check-update"},
		Install: "pip install aider-install && aider-install"},
	// mini-SWE-agent: agente de correção de bugs que age em texto simples (um
	// comando bash por passo), o que rende melhor com modelos locais pequenos do
	// que agentes que exigem chamada de função. Usa o servidor de IA dos Ajustes
	// ({base_url} e {model} são preenchidos pelo motor).
	// MSWEA_CONFIGURED pula o assistente interativo do primeiro uso (que
	// travaria esperando digitação); o custo é ignorado porque modelo local não tem preço.
	{ID: "miniswe", Name: "mini-SWE-agent (modelo dos Ajustes)", Bin: "mini",
		Args: []string{"-c", "mini_textbased.yaml", "-c", "model.model_kwargs.api_base={base_url}",
			"--model-class", "litellm_textbased", "-m", "{model}",
			"-t", "{prompt}", "-y", "-l", "0", "--exit-immediately"},
		Env:     []string{"MSWEA_CONFIGURED=true", "MSWEA_SILENT_STARTUP=1", "MSWEA_COST_TRACKING=ignore_errors"},
		Install: "pip install mini-swe-agent"},
}

// maxPrompt cabe com folga na linha de comando do Windows (32 767 caracteres).
const maxPrompt = 20000

// lookPath é trocado nos testes.
var lookPath = exec.LookPath

// Detect devolve todos os agentes conhecidos, marcando os instalados.
func Detect() []Agent {
	out := make([]Agent, len(Known))
	for i, a := range Known {
		if p, err := lookPath(a.Bin); err == nil {
			a.Path, a.Found = p, true
		}
		out[i] = a
	}
	return out
}

// Find devolve o agente instalado com esse id.
func Find(id string) (Agent, bool) {
	for _, a := range Detect() {
		if a.ID == id && a.Found {
			return a, true
		}
	}
	return Agent{}, false
}

// Event é uma linha de progresso para o cartão da tarefa.
type Event struct {
	Kind   string // "text" (o agente falou), "tool" (usou uma ferramenta), "log" (saída bruta)
	Text   string
	Target string
}

// Run chama o agente na pasta do projeto e devolve o resumo final.
func Run(ctx context.Context, a Agent, dir, prompt string, onEvent func(Event)) (string, error) {
	if !a.Found {
		return "", fmt.Errorf("%s não está instalado (%s)", a.Name, a.Install)
	}
	if r := []rune(prompt); len(r) > maxPrompt {
		prompt = string(r[:maxPrompt]) + "\n[…pedido cortado]"
	}
	// {nome} de Vars primeiro e {prompt} por último, para que um pedido que
	// contenha o texto "{model}" não seja alterado.
	args := make([]string, len(a.Args))
	for i, s := range a.Args {
		for k, v := range a.Vars {
			s = strings.ReplaceAll(s, "{"+k+"}", v)
		}
		args[i] = strings.ReplaceAll(s, "{prompt}", prompt)
	}
	ctx, cancel := context.WithTimeout(ctx, 30*time.Minute)
	defer cancel()
	cmd, err := command(ctx, a.Path, args)
	if err != nil {
		return "", err
	}
	cmd.Dir = dir
	if len(a.Env) > 0 {
		cmd.Env = append(os.Environ(), a.Env...)
	}
	stdout, err := cmd.StdoutPipe()
	if err != nil {
		return "", err
	}
	var stderr strings.Builder
	cmd.Stderr = &limited{w: &stderr, n: 8000}
	if err := cmd.Start(); err != nil {
		return "", fmt.Errorf("não consegui abrir %s: %w", a.Name, err)
	}
	summary := read(stdout, a.Format, onEvent)
	err = cmd.Wait()
	if ctx.Err() != nil {
		if errors.Is(ctx.Err(), context.DeadlineExceeded) {
			return summary, errors.New("o agente passou de 30 minutos e foi parado")
		}
		return summary, ctx.Err()
	}
	if err != nil {
		msg := strings.TrimSpace(stderr.String())
		if msg == "" {
			msg = err.Error()
		}
		return summary, fmt.Errorf("%s terminou com erro: %s", a.Name, lastLines(msg, 6))
	}
	return summary, nil
}

// command monta o processo, com a janela do console escondida no Windows.
// Os agentes instalados pelo npm no Windows são atalhos .cmd; em vez de passar o
// pedido pelo cmd.exe (que interpretaria & | > do texto como comandos), o Fábrica
// lê o atalho e chama o node com o script dele.
func command(ctx context.Context, path string, args []string) (*exec.Cmd, error) {
	if low := strings.ToLower(path); strings.HasSuffix(low, ".cmd") || strings.HasSuffix(low, ".bat") {
		if node, script, err := resolveShim(path); err == nil {
			// caminho rápido: chama o node com o script do atalho (preserva o texto todo)
			path, args = node, append([]string{script}, args...)
		} else {
			// não deu pra ler o atalho (formato fora do padrão): roda o .cmd direto.
			// O Go (>=1.21.4) escapa & | > " com segurança para .cmd/.bat, mas não
			// aceita quebra de linha no argumento; achatamos para uma linha só (o
			// agente recebe o pedido mesmo assim). Melhor rodar do que abortar.
			flat := make([]string, len(args))
			for i, a := range args {
				flat[i] = strings.ReplaceAll(strings.ReplaceAll(a, "\r", " "), "\n", " ")
			}
			args = flat
		}
	}
	cmd := exec.CommandContext(ctx, path, args...)
	hideConsole(cmd)
	return cmd, nil
}

// shimScript acha o script .js num atalho do npm/pnpm/yarn, aceitando as
// variações do prefixo do diretório ("%dp0%\", "%~dp0%\", "%~dp0\") e o
// separador (\ ou /): "%dp0%\node_modules\pacote\cli.js", "%~dp0/.../index.js".
var shimScript = regexp.MustCompile(`(?i)"(?:%~?dp0%?[\\/])?([^"%]+\.(?:js|mjs|cjs))"`)

func resolveShim(path string) (node, script string, err error) {
	b, err := os.ReadFile(path)
	if err != nil {
		return "", "", err
	}
	m := shimScript.FindSubmatch(b)
	if m == nil {
		return "", "", fmt.Errorf("não reconheci o atalho %s; instale a versão nativa do agente", filepath.Base(path))
	}
	dir := filepath.Dir(path)
	script = filepath.Join(dir, filepath.FromSlash(strings.ReplaceAll(string(m[1]), "\\", "/")))
	if _, err := os.Stat(script); err != nil {
		return "", "", fmt.Errorf("o script do agente não existe: %s", script)
	}
	node = filepath.Join(dir, "node.exe")
	if _, err := os.Stat(node); err != nil {
		if node, err = lookPath("node"); err != nil {
			return "", "", errors.New("o agente precisa do Node.js (nodejs.org)")
		}
	}
	return node, script, nil
}

// read lê a saída do agente e devolve o resumo (a última fala dele).
func read(r io.Reader, format string, onEvent func(Event)) string {
	emit := func(ev Event) {
		if onEvent != nil {
			onEvent(ev)
		}
	}
	sc := bufio.NewScanner(r)
	sc.Buffer(make([]byte, 64*1024), 8*1024*1024)
	var last string
	var tail []string
	for sc.Scan() {
		line := sc.Text()
		if format == "claude-json" {
			if s, ok := claudeLine(line, emit); ok {
				if s != "" {
					last = s
				}
				continue
			}
		}
		if strings.TrimSpace(line) == "" {
			continue
		}
		emit(Event{Kind: "log", Text: line})
		tail = append(tail, line)
		if len(tail) > 15 {
			tail = tail[1:]
		}
	}
	if last == "" {
		last = strings.TrimSpace(strings.Join(tail, "\n"))
	}
	return last
}

// claudeLine entende uma linha do --output-format stream-json do Claude Code.
func claudeLine(line string, emit func(Event)) (string, bool) {
	var m struct {
		Type    string `json:"type"`
		Result  string `json:"result"`
		Message struct {
			Content []struct {
				Type  string          `json:"type"`
				Text  string          `json:"text"`
				Name  string          `json:"name"`
				Input json.RawMessage `json:"input"`
			} `json:"content"`
		} `json:"message"`
	}
	if json.Unmarshal([]byte(line), &m) != nil || m.Type == "" {
		return "", false
	}
	switch m.Type {
	case "assistant":
		var said string
		for _, c := range m.Message.Content {
			switch c.Type {
			case "text":
				if t := strings.TrimSpace(c.Text); t != "" {
					emit(Event{Kind: "text", Text: t})
					said = t
				}
			case "tool_use":
				emit(Event{Kind: "tool", Text: c.Name, Target: toolTarget(c.Input)})
			}
		}
		return said, true
	case "result":
		return strings.TrimSpace(m.Result), true
	}
	return "", true // system, user (resultado de ferramenta): não mostra
}

func toolTarget(raw json.RawMessage) string {
	var in map[string]any
	if json.Unmarshal(raw, &in) != nil {
		return ""
	}
	for _, k := range []string{"file_path", "path", "command", "pattern", "url", "description"} {
		if s, ok := in[k].(string); ok && s != "" {
			if len(s) > 120 {
				s = s[:120] + "…"
			}
			return s
		}
	}
	return ""
}

type limited struct {
	w io.Writer
	n int
}

func (l *limited) Write(p []byte) (int, error) {
	if l.n > 0 {
		k := min(len(p), l.n)
		l.w.Write(p[:k])
		l.n -= k
	}
	return len(p), nil
}

func lastLines(s string, n int) string {
	lines := strings.Split(strings.TrimSpace(s), "\n")
	if len(lines) > n {
		lines = lines[len(lines)-n:]
	}
	return strings.Join(lines, "\n")
}
