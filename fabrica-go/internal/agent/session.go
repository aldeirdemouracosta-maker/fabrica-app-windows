// Package agent é o laço do agente: a cada passo o modelo escolhe uma ação em
// JSON (formato garantido por JSON schema), o Fábrica executa e devolve o
// resultado, até "finish". As edições ficam no Overlay até serem aplicadas.
package agent

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"time"

	"fabrica/internal/ai"
	"fabrica/internal/gates"
	"fabrica/internal/mcpx"
	"fabrica/internal/repomap"
	"fabrica/internal/skills"
	"fabrica/internal/workspace"
	"fabrica/internal/ziputil"
)

// Action é a resposta do modelo a cada passo.
type Action struct {
	Thought string         `json:"thought"`
	Action  string         `json:"action"`
	Path    string         `json:"path,omitempty"`
	Old     string         `json:"old,omitempty"`
	New     string         `json:"new,omitempty"`
	Content string         `json:"content,omitempty"`
	Query   string         `json:"query,omitempty"`
	Command string         `json:"command,omitempty"`
	Skill   string         `json:"skill,omitempty"`
	Tool    string         `json:"tool,omitempty"`
	Args    map[string]any `json:"args,omitempty"`
	Summary string         `json:"summary,omitempty"`
	Start   int            `json:"start_line,omitempty"`
}

var Actions = []string{"list_files", "read_file", "search", "edit_file", "write_file", "run_gates", "run_command", "mcp_call", "use_skill", "finish"}

var actionDesc = map[string]string{
	"list_files": `Lista arquivos (path "." = projeto).`,
	"read_file":  `Lê um arquivo com números de linha (400 por vez); num .zip lista o conteúdo, e "pacote.zip!pasta/arquivo" lê um arquivo de dentro.`,
	"search":     "Procura um texto no projeto.",
	"edit_file":  "Troca o trecho exato old por new (old vazio = acrescenta no fim; arquivo novo se não existir). Leia antes.",
	"write_file": "Grava o arquivo inteiro (prefira edit_file).",
	"run_gates":  "Roda compilação e testes numa cópia com suas edições.",
	"run_command": "Roda um comando no projeto real (ex.: pip install -r requirements.txt) — o usuário aprova antes; " +
		"para editar código use edit_file.",
	"mcp_call":  "Chama uma ferramenta externa (ReVa, navegador…) pelo nome dela.",
	"use_skill": "Lê as instruções completas de uma skill da lista SKILLS, só quando o pedido for exatamente o trabalho dela.",
	"finish":    "Termina a tarefa, com um resumo curto em português.",
}

// actionFields: os campos (além de thought) que cada ação aceita, no mesmo
// formato de internal/ai.Tool.Parameters — usado só no tool calling nativo.
var actionFields = map[string]map[string]any{
	"list_files":  {"path": strT},
	"read_file":   {"path": strT, "start_line": intT},
	"search":      {"query": strT, "path": strT},
	"edit_file":   {"path": strT, "old": strT, "new": strT},
	"write_file":  {"path": strT, "content": strT},
	"run_gates":   {},
	"run_command": {"command": strT},
	"mcp_call":    {"tool": strT, "args": map[string]any{"type": "object"}},
	"use_skill":   {"skill": strT},
	"finish":      {"summary": strT},
}

// actionTools monta as ferramentas (tool calling nativo) a partir das mesmas
// ações do Schema(), uma por ação, com thought sempre junto.
func actionTools() []ai.Tool {
	out := make([]ai.Tool, len(Actions))
	for i, a := range Actions {
		props := map[string]any{"thought": strT}
		for k, v := range actionFields[a] {
			props[k] = v
		}
		out[i] = ai.Tool{Name: a, Description: actionDesc[a],
			Parameters: map[string]any{"type": "object", "properties": props, "required": []string{"thought"}}}
	}
	return out
}

var strT = map[string]any{"type": "string"}
var intT = map[string]any{"type": "integer"}

// Schema restringe a resposta do modelo (llama.cpp aplica por gramática).
func Schema() map[string]any {
	str := map[string]any{"type": "string"}
	return map[string]any{
		"type": "object",
		"properties": map[string]any{
			"thought":    str,
			"action":     map[string]any{"type": "string", "enum": Actions},
			"path":       str,
			"old":        str,
			"new":        str,
			"content":    str,
			"query":      str,
			"command":    str,
			"skill":      str,
			"tool":       str,
			"args":       map[string]any{"type": "object"},
			"summary":    str,
			"start_line": map[string]any{"type": "integer"},
		},
		"required": []string{"thought", "action"},
	}
}

type Step struct {
	N           int    `json:"n"`
	Thought     string `json:"thought"`
	Action      string `json:"action"`
	Target      string `json:"target"`
	OK          bool   `json:"ok"`
	Observation string `json:"observation"`
}

type Event struct {
	Kind    string `json:"kind"` // thinking | tokens | step | gates
	Step    *Step  `json:"step,omitempty"`
	Text    string `json:"text,omitempty"`
	N       int    `json:"n,omitempty"`
	Thought string `json:"thought,omitempty"` // o que a IA está pensando, enquanto escreve
	Action  string `json:"action,omitempty"`  // a ação que ela está escolhendo
}

var (
	liveThought = regexp.MustCompile(`"thought"\s*:\s*"((?:[^"\\]|\\.)*)`)
	liveAction  = regexp.MustCompile(`"action"\s*:\s*"([a-z_]+)"`)
)

// partial lê o pensamento e a ação de um JSON ainda incompleto (streaming).
func partial(raw string) (thought, action string) {
	if m := liveThought.FindStringSubmatch(raw); m != nil {
		thought = strings.NewReplacer(`\"`, `"`, `\n`, " ", `\\`, `\`).Replace(m[1])
	}
	if m := liveAction.FindStringSubmatch(raw); m != nil {
		action = m[1]
	}
	return
}

type Result struct {
	Status     string   `json:"status"` // finished | max_steps | cancelled | error
	Summary    string   `json:"summary"`
	GatesGreen *bool    `json:"gates_green"`
	Changes    []Change `json:"-"`
	Diff       string   `json:"diff"`
	Steps      []Step   `json:"steps"`
}

type Session struct {
	// Chat chama o modelo; onToken (pode ser nil) recebe os pedaços da resposta.
	Chat func(ctx context.Context, msgs []ai.Message, schema map[string]any, onToken func(string)) (string, error)
	// ChatTools (opcional): tool calling nativo da API, sem streaming. Quando o
	// servidor não aceita "tools" ou nunca chama uma, a sessão desiste dele na
	// primeira vez e usa só Chat (JSON schema) pelo resto da tarefa.
	ChatTools func(ctx context.Context, msgs []ai.Message, tools []ai.Tool) (ai.ToolCall, bool, string, error)
	// Approve pergunta ao usuário antes de rodar um comando no projeto (nil = nunca roda).
	Approve func(command string) bool
	// Skills ativas (padrão SKILL.md); o prompt leva só o catálogo.
	Skills       []skills.Skill
	Overlay      *Overlay
	MCP          *mcpx.Manager
	Green        bool
	MaxSteps     int
	CtxTokens    int
	OnEvent      func(Event)
	Instructions string // AGENTS.md e memória do projeto
	// ReadOnly: análise. O agente lê, procura e roda os testes, mas não altera arquivos.
	ReadOnly bool

	steps            []Step
	lastGates        *bool
	usedMCP          bool
	toolsUnsupported bool // já tentou ChatTools e o servidor não chamou nenhuma
}

func (s *Session) emit(e Event) {
	if s.OnEvent != nil {
		s.OnEvent(e)
	}
}

func (s *Session) Run(ctx context.Context, goal string) Result {
	ws := s.Overlay.WS
	if s.MaxSteps == 0 {
		s.MaxSteps = 25
	}
	if s.Green {
		obs, ok := s.runGates(ctx)
		s.record(Step{N: 1, Thought: "ver o estado atual dos testes", Action: "run_gates", OK: ok, Observation: obs})
	}
	invalid, repeats := 0, map[string]int{}
	for len(s.steps) < s.MaxSteps {
		if ctx.Err() != nil {
			return s.result("cancelled", "cancelado")
		}
		n := len(s.steps) + 1
		s.emit(Event{Kind: "thinking", N: n})
		msgs := s.messages(goal, ws)

		if s.ChatTools != nil && !s.toolsUnsupported {
			call, ok, _, err := s.ChatTools(ctx, msgs, actionTools())
			if err != nil {
				if ctx.Err() != nil {
					return s.result("cancelled", "cancelado")
				}
				return s.result("error", err.Error())
			}
			if ok {
				var act Action
				if json.Unmarshal(call.Args, &act) == nil {
					act.Action = call.Name
					if res, done := s.handleAction(ctx, n, act, repeats); done {
						return res
					}
					continue
				}
			}
			s.toolsUnsupported = true // não chamou nenhuma ferramenta (ou veio ilegível): usa só JSON schema daqui pra frente
		}

		pieces := 0
		var sofar strings.Builder
		raw, err := s.Chat(ctx, msgs, Schema(), func(piece string) {
			// cada pedaço do streaming ≈ 1 token; a cada 8 mostra o que a IA está pensando
			sofar.WriteString(piece)
			if pieces++; pieces%8 == 0 {
				th, act := partial(sofar.String())
				s.emit(Event{Kind: "tokens", N: n, Text: fmt.Sprint(pieces), Thought: th, Action: act})
			}
		})
		if err != nil {
			if ctx.Err() != nil {
				return s.result("cancelled", "cancelado")
			}
			return s.result("error", err.Error())
		}
		act, err := parseAction(raw)
		if err != nil {
			invalid++
			s.record(Step{N: n, Action: "?", Observation: "Resposta inválida: responda só com um objeto JSON com thought e action."})
			if invalid >= 3 {
				return s.result("error", "o modelo respondeu fora do formato 3 vezes seguidas")
			}
			continue
		}
		invalid = 0
		if res, done := s.handleAction(ctx, n, act, repeats); done {
			return res
		}
	}
	return s.result("max_steps", "limite de passos atingido — "+s.progressNote()+
		". Peça de novo com mais detalhes ou divida em partes menores.")
}

// handleAction trata uma ação já decodificada (venha do JSON schema ou de uma
// chamada de ferramenta nativa). done=true quer dizer "devolva res do Run";
// done=false quer dizer "siga para o próximo passo do laço".
func (s *Session) handleAction(ctx context.Context, n int, act Action, repeats map[string]int) (Result, bool) {
	ws := s.Overlay.WS
	key := act.Action + "|" + act.Path + "|" + act.Query + "|" + act.Old + "|" + act.Tool + "|" + act.Command
	repeats[key]++
	if act.Action != "run_gates" && act.Action != "finish" {
		if repeats[key] >= 4 {
			return s.result("error", "o agente repetiu a mesma ação sem progresso — "+s.progressNote()), true
		}
		if repeats[key] >= 2 {
			// avisa o modelo em vez de desistir: ele costuma mudar de estratégia
			s.record(Step{N: n, Thought: act.Thought, Action: act.Action, Target: target(act),
				Observation: "AVISO: você já fez exatamente isso antes e o resultado está no histórico. " +
					"Não repita: use o que já leu e faça o próximo passo (editar, outra ação ou finish)."})
			return Result{}, false
		}
	}
	if act.Action == "finish" {
		if s.Green && (s.lastGates == nil || !*s.lastGates) && len(gates.Detect(ws.Root)) > 0 {
			s.record(Step{N: n, Thought: act.Thought, Action: "finish", Observation: "Recusado: os testes ainda não passaram. Corrija e rode run_gates."})
			return Result{}, false
		}
		if len(s.Overlay.Changes()) > 0 && s.lastGates == nil && len(gates.Detect(ws.Root)) > 0 {
			obs, ok := s.runGates(ctx)
			s.record(Step{N: n, Thought: "conferir os testes antes de terminar", Action: "run_gates", OK: ok, Observation: obs})
		}
		summary := act.Summary
		if summary == "" {
			summary = act.Thought
		}
		return s.result("finished", summary), true
	}
	obs, ok := s.execute(ctx, act)
	s.record(Step{N: n, Thought: act.Thought, Action: act.Action, Target: target(act), OK: ok, Observation: obs})
	if ok && (act.Action == "edit_file" || act.Action == "write_file") {
		clear(repeats) // depois de mudar um arquivo, reler ou testar de novo é progresso
	}
	return Result{}, false
}

func target(a Action) string {
	switch {
	case a.Tool != "":
		return a.Tool
	case a.Path != "":
		return a.Path
	case a.Query != "":
		return a.Query
	case a.Command != "":
		return a.Command
	case a.Skill != "":
		return a.Skill
	}
	return ""
}

// progressNote resume o que o agente fez (para mensagens de limite/repetição).
func (s *Session) progressNote() string {
	counts := map[string]int{}
	var order []string
	for _, st := range s.steps {
		if counts[st.Action] == 0 {
			order = append(order, st.Action)
		}
		counts[st.Action]++
	}
	var parts []string
	for _, a := range order {
		parts = append(parts, fmt.Sprintf("%s ×%d", a, counts[a]))
	}
	note := fmt.Sprintf("%d passo(s): %s", len(s.steps), strings.Join(parts, ", "))
	if n := len(s.Overlay.Changes()); n > 0 {
		note += fmt.Sprintf("; %d arquivo(s) alterado(s) até aqui", n)
	}
	return note
}

func (s *Session) record(st Step) {
	s.steps = append(s.steps, st)
	s.emit(Event{Kind: "step", Step: &st})
}

func (s *Session) result(status, summary string) Result {
	return Result{Status: status, Summary: summary, GatesGreen: s.lastGates,
		Changes: s.Overlay.Changes(), Diff: s.Overlay.Diff(), Steps: s.steps}
}

var fence = regexp.MustCompile("(?s)^```(?:json)?\\s*(.*?)\\s*```$")

func parseAction(raw string) (Action, error) {
	raw = strings.TrimSpace(raw)
	if i := strings.Index(raw, "</think>"); i >= 0 {
		raw = strings.TrimSpace(raw[i+len("</think>"):])
	}
	if m := fence.FindStringSubmatch(raw); m != nil {
		raw = m[1]
	}
	if i := strings.IndexByte(raw, '{'); i > 0 {
		raw = raw[i:]
	}
	var a Action
	dec := json.NewDecoder(strings.NewReader(raw))
	if err := dec.Decode(&a); err != nil {
		return a, err
	}
	a.Action = strings.TrimSpace(a.Action)
	for _, v := range Actions {
		if a.Action == v {
			return a, nil
		}
	}
	return a, fmt.Errorf("ação desconhecida: %q", a.Action)
}

func (s *Session) runGates(ctx context.Context) (string, bool) {
	s.emit(Event{Kind: "gates"})
	ws := s.Overlay.WS
	var pending []gates.Pending
	for _, c := range s.Overlay.Changes() {
		if !filepath.IsAbs(c.Rel) {
			pending = append(pending, gates.Pending{Rel: c.Rel, Content: c.Content})
		}
	}
	rs, err := gates.Run(ctx, ws.Root, pending, 3*time.Minute, nil)
	if err != nil {
		return "ERRO ao rodar os testes: " + err.Error(), false
	}
	if len(rs) == 0 {
		return gates.Summary(rs), true
	}
	ok := gates.AllOK(rs)
	s.lastGates = &ok
	return gates.Summary(rs), ok
}

// sensitiveFile: arquivos de segredo que o agente não deve editar/sobrescrever.
func sensitiveFile(path string) bool {
	b := strings.ToLower(filepath.Base(path))
	if b == ".env.example" || b == ".env.sample" || b == ".env.template" {
		return false // modelos de exemplo são seguros
	}
	if b == ".env" || strings.HasPrefix(b, ".env.") {
		return true
	}
	switch b {
	case "id_rsa", "id_dsa", "id_ecdsa", "id_ed25519", "credentials.json", ".npmrc", ".pypirc", ".netrc", ".htpasswd":
		return true
	}
	return strings.HasSuffix(b, ".pem") || strings.HasSuffix(b, ".key") || strings.HasSuffix(b, ".pfx") || strings.HasSuffix(b, ".p12")
}

// destructiveRm: "rm -rf" (em qualquer ordem de flags) numa raiz perigosa
// (/, ~, $HOME, *, ..), não num caminho específico do projeto.
var destructiveRm = regexp.MustCompile(`(?i)\brm\s+-[a-z]*[rf][a-z]*\s+(-[a-z]+\s+)*(/\*?|~|\$home|\*|\.\.)(\s|$|;|&)`)

// destructiveCommand: comandos claramente catastróficos (fora do escopo normal
// de uma tarefa). O usuário revisa e desfaz mudanças de arquivo; isto é só para
// barrar o que destrói o sistema ou escapa do projeto.
func destructiveCommand(cmd string) string {
	c := strings.ToLower(cmd)
	switch {
	case strings.Contains(c, "--no-preserve-root"):
		return "rm --no-preserve-root"
	case destructiveRm.MatchString(c):
		return "rm -rf numa raiz do sistema"
	case strings.Contains(c, "mkfs"):
		return "mkfs (formata disco)"
	case regexp.MustCompile(`\bdd\b.*of=/dev/`).MatchString(c):
		return "dd gravando em /dev/"
	case strings.Contains(c, "> /dev/sd") || strings.Contains(c, ">/dev/sd"):
		return "escrita direta em disco (/dev/sd*)"
	case regexp.MustCompile(`:\s*\(\s*\)\s*\{\s*:\s*\|\s*:`).MatchString(c):
		return "fork bomb"
	case regexp.MustCompile(`\bgit\s+push\b.*(--force|\s-f(\s|$))`).MatchString(c):
		return "git push --force"
	case regexp.MustCompile(`\bgit\s+reset\s+--hard\b`).MatchString(c):
		return "git reset --hard"
	}
	return ""
}

func (s *Session) execute(ctx context.Context, a Action) (string, bool) {
	ws := s.Overlay.WS
	switch a.Action {
	case "run_gates":
		return s.runGates(ctx)
	case "run_command":
		if s.ReadOnly && !isReadOnly(a.Command) {
			return "ERRO: " + readOnlyMsg, false
		}
		if bad := destructiveCommand(a.Command); bad != "" {
			return "ERRO: comando bloqueado por segurança (" + bad + "). Se precisa mesmo disso, o usuário deve rodar à mão.", false
		}
		return s.runCommand(ctx, a.Command)
	case "use_skill":
		sk, ok := skills.Find(s.Skills, a.Skill)
		if !ok {
			return "ERRO: skill não encontrada: " + a.Skill + ". Use um nome da lista SKILLS.", false
		}
		return "INSTRUÇÕES DA SKILL " + sk.Name + " (siga-as):\n" + clip(sk.Body(), 8000), true
	case "mcp_call":
		s.usedMCP = true
		if s.MCP == nil {
			return "ERRO: nenhum servidor MCP conectado.", false
		}
		out, err := s.MCP.Call(ctx, a.Tool, a.Args)
		if err != nil {
			return "ERRO: " + err.Error(), false
		}
		return clip(out, 6000), true
	}
	if zp, inner, ok := ziputil.Split(a.Path); ok && a.Action == "read_file" {
		zabs, err := ws.Resolve(zp)
		if err != nil {
			return "ERRO: " + err.Error(), false
		}
		text, err := ziputil.Read(zabs, inner)
		if err != nil {
			return "ERRO: " + err.Error(), false
		}
		return numbered(text, a.Start, 400), true
	}
	abs, err := ws.Resolve(a.Path)
	if err != nil {
		var oe *workspace.OutsideError
		if errors.As(err, &oe) {
			return fmt.Sprintf("ERRO: %v. O usuário não permitiu; trabalhe dentro do projeto %s.", err, ws.Root), false
		}
		return "ERRO: " + err.Error(), false
	}
	switch a.Action {
	case "list_files":
		files, cut := ws.ListFiles(abs, 300)
		if len(files) == 0 {
			if st, err := os.Stat(abs); err != nil || !st.IsDir() {
				return "ERRO: pasta não existe: " + a.Path, false
			}
			return "(pasta vazia)", true
		}
		out := strings.Join(files, "\n")
		if cut {
			out += "\n[… lista cortada em 300 arquivos; use search ou uma subpasta]"
		}
		return out, true
	case "read_file":
		if ziputil.IsZip(abs) {
			list, err := ziputil.List(abs)
			if err != nil {
				return "ERRO: " + err.Error(), false
			}
			return list, true
		}
		text, err := s.Overlay.Read(abs)
		if err != nil {
			return "ERRO: " + err.Error(), false
		}
		return numbered(text, a.Start, 400), true
	case "search":
		return s.search(abs, a.Query), true
	case "write_file", "edit_file":
		if s.ReadOnly {
			return "ERRO: " + readOnlyMsg, false
		}
		if sensitiveFile(abs) {
			return "ERRO: não edito arquivos de segredo (" + ws.Rel(abs) + "). Se for necessário, o usuário mesmo altera.", false
		}
	}
	switch a.Action {
	case "write_file":
		if s.Overlay.Exists(abs) && !s.Overlay.WasRead(abs) {
			return "ERRO: leia " + a.Path + " com read_file antes de sobrescrevê-lo.", false
		}
		s.Overlay.Write(abs, a.Content)
		s.lastGates = nil
		return fmt.Sprintf("OK: %s gravado (%d linhas, pendente até aplicar).", ws.Rel(abs), strings.Count(a.Content, "\n")+1), true
	case "edit_file":
		return s.edit(abs, a)
	}
	return "ERRO: ação desconhecida", false
}

func (s *Session) edit(abs string, a Action) (string, bool) {
	ws := s.Overlay.WS
	if !s.Overlay.Exists(abs) {
		if a.Old == "" {
			s.Overlay.Write(abs, a.New)
			s.lastGates = nil
			return "OK: arquivo novo " + ws.Rel(abs), true
		}
		return "ERRO: arquivo não existe: " + a.Path, false
	}
	if !s.Overlay.WasRead(abs) {
		return "ERRO: leia " + a.Path + " com read_file antes de alterá-lo.", false
	}
	text, err := s.Overlay.Read(abs)
	if err != nil {
		return "ERRO: " + err.Error(), false
	}
	var updated string
	switch {
	case a.Old == "":
		updated = text
		if updated != "" && !strings.HasSuffix(updated, "\n") {
			updated += "\n"
		}
		updated += a.New
	case strings.Count(text, a.Old) == 1:
		updated = strings.Replace(text, a.Old, a.New, 1)
	case strings.Count(text, a.Old) > 1:
		return "ERRO: o trecho old aparece mais de uma vez; inclua mais linhas para ficar único.", false
	default:
		var ok bool
		if updated, ok = looseReplace(text, a.Old, a.New); !ok {
			return "ERRO: trecho old não encontrado. Leia o arquivo de novo e copie o trecho exato.", false
		}
	}
	s.Overlay.Write(abs, updated)
	s.lastGates = nil
	return "OK: editado. Trecho agora:\n" + around(updated, a.New), true
}

// looseReplace tolera diferenças de espaço no fim das linhas e de indentação.
func looseReplace(text, old, new string) (string, bool) {
	norm := func(s string) string { return strings.TrimSpace(s) }
	lines := strings.Split(text, "\n")
	want := strings.Split(strings.Trim(old, "\n"), "\n")
	for i := 0; i+len(want) <= len(lines); i++ {
		match := true
		for j, w := range want {
			if norm(lines[i+j]) != norm(w) {
				match = false
				break
			}
		}
		if match {
			out := append(append(append([]string{}, lines[:i]...), strings.Split(strings.TrimSuffix(new, "\n"), "\n")...), lines[i+len(want):]...)
			return strings.Join(out, "\n"), true
		}
	}
	return "", false
}

func around(text, piece string) string {
	i := strings.Index(text, piece)
	if i < 0 || piece == "" {
		return clip(text, 800)
	}
	start := strings.LastIndex(text[:i], "\n")
	lineNo := strings.Count(text[:max(start, 0)], "\n") + 1
	return numbered(text, max(1, lineNo-2), strings.Count(piece, "\n")+6)
}

func numbered(text string, start, count int) string {
	lines := strings.Split(text, "\n")
	if start < 1 {
		start = 1
	}
	if start > len(lines) {
		return fmt.Sprintf("(o arquivo tem só %d linhas)", len(lines))
	}
	end := min(len(lines), start-1+count)
	var sb strings.Builder
	for i := start - 1; i < end; i++ {
		fmt.Fprintf(&sb, "%4d| %s\n", i+1, lines[i])
	}
	if end < len(lines) {
		fmt.Fprintf(&sb, "[… %d linhas no total; use start_line=%d para continuar]", len(lines), end+1)
	}
	return sb.String()
}

func (s *Session) search(dir, query string) string {
	if strings.TrimSpace(query) == "" {
		return "ERRO: informe query"
	}
	ws := s.Overlay.WS
	files, _ := ws.ListFiles(dir, 3000)
	var hits []string
	q := strings.ToLower(query)
	for _, rel := range files {
		abs, err := ws.Resolve(rel)
		if err != nil {
			continue
		}
		text, err := s.Overlay.disk(abs)
		if err != nil {
			continue
		}
		for i, line := range strings.Split(text, "\n") {
			if strings.Contains(strings.ToLower(line), q) {
				hits = append(hits, fmt.Sprintf("%s:%d: %s", rel, i+1, strings.TrimSpace(clip(line, 200))))
				if len(hits) >= 60 {
					return strings.Join(hits, "\n") + "\n[… mais resultados; refine a busca]"
				}
			}
		}
	}
	if len(hits) == 0 {
		return "Nada encontrado para: " + query
	}
	return strings.Join(hits, "\n")
}

func clip(s string, n int) string {
	if len(s) <= n {
		return s
	}
	return s[:n] + " […]"
}

func (s *Session) messages(goal string, ws *workspace.Workspace) []ai.Message {
	// o mapa ocupa até ~1/5 do contexto (contexto em tokens ≈ 3 caracteres cada)
	mapBudget := min(8000, max(1500, s.CtxTokens*3/5))
	sys := systemPrompt(ws, s.mcpTools(goal), s.Green, s.Approve != nil, s.Instructions, mapBudget)
	if s.ReadOnly {
		sys += "\nMODO ANÁLISE: " + readOnlyMsg + " No finish, o summary é a resposta completa ao usuário: " +
			"uma lista objetiva do que encontrou (arquivo e linha, erro dos testes, o que falta), só com o que você leu ou rodou. " +
			"Termine sugerindo o pedido que resolveria, ex.: \"corrija as pendências\".\n"
	}
	if cat := skills.Catalog(s.Skills, 2500); cat != "" {
		sys += "\nSKILLS (use_skill {skill} para ler as instruções completas):\n" + cat
	}
	var hist strings.Builder
	budget := max(4000, s.CtxTokens*3) - len(sys) - len(goal) - 2000
	// os passos mais recentes ficam inteiros; os antigos viram uma linha
	lines := make([]string, len(s.steps))
	size := 0
	for i := len(s.steps) - 1; i >= 0; i-- {
		st := s.steps[i]
		full := fmt.Sprintf("Passo %d: %s %s\nPensamento: %s\nResultado:\n%s\n", st.N, st.Action, st.Target, st.Thought, clip(st.Observation, 4000))
		if size+len(full) > budget {
			mark := "ok"
			if !st.OK {
				mark = "erro"
			}
			full = fmt.Sprintf("Passo %d: %s %s (%s; detalhes resumidos)\n", st.N, st.Action, st.Target, mark)
		}
		size += len(full)
		lines[i] = full
	}
	for _, l := range lines {
		hist.WriteString(l)
	}
	user := "OBJETIVO: " + goal + "\n\n"
	if hist.Len() > 0 {
		user += "HISTÓRICO:\n" + hist.String() + "\n"
	}
	user += "Responda com o próximo passo (um objeto JSON)."
	return []ai.Message{{Role: "system", Content: sys}, {Role: "user", Content: user}}
}

// Palavras que indicam engenharia reversa: só então as ferramentas do Ghidra
// (dezenas) entram no prompt, que é pequeno nos modelos locais.
var reWords = []string{"ghidra", "reva", "binari", "decompil", "desmont", "assembly", "engenharia reversa",
	".exe", ".dll", ".so", ".elf", "firmware", "malware", "funcao main", "função main", "endereco", "endereço", "mcp"}

// webWords ativam o robô de tela (Playwright: navegador, cliques, prints).
var webWords = []string{"site", "pagina", "página", "navegador", "botao", "botão", "botoes", "botões", "clique",
	"clicar", "tela", "http", "localhost", "web", "formulario", "formulário", "login", "playwright", "interface"}

// deskWords ativam o robô de tela de programas Windows (.exe, janelas).
var deskWords = []string{".exe", "janela", "programa", "aplicativo", "aplicação", "desktop", "pywinauto",
	"botao", "botão", "menu", "campo", "clique", "clicar", "tela", "formulario", "formulário", "janelas"}

// visualWords liga o robô visual quando o pedido fala de olhar a tela.
var visualWords = []string{"visual", "aparência", "aparencia", "layout", "ícone", "icone", "print", "screenshot", "midscene", "testar a tela", "testa a tela", "olhando a tela"}

// securityWords liga a auditoria de segurança (Strix) quando o pedido fala de falhas/segurança.
var securityWords = []string{"segurança", "seguranca", "vulnerabilidade", "vulneravel", "vulnerável", "pentest", "invasão", "invasao",
	"falha de seguranca", "falha de segurança", "owasp", "xss", "sql injection", "injeção", "injecao", "strix", "auditar", "auditoria"}

// serverWords: palavras que ligam as ferramentas de cada servidor. Servidores
// que não estão aqui entram sempre.
var serverWords = map[string][]string{"ReVa": reWords, "Navegador": webWords, "DesktopWin": deskWords, "DesktopLinux": deskWords, "Midscene": visualWords, "Strix": securityWords}

func (s *Session) mcpTools(goal string) []mcpx.Tool {
	if s.MCP == nil {
		return nil
	}
	g := strings.ToLower(goal)
	var out []mcpx.Tool
	for _, t := range s.MCP.Tools() {
		words, gated := serverWords[t.Server]
		if !gated || s.usedMCP {
			out = append(out, t)
			continue
		}
		for _, w := range words {
			if strings.Contains(g, w) {
				out = append(out, t)
				break
			}
		}
	}
	return out
}

const readOnlyMsg = "esta tarefa é só de análise: não altere arquivos. Leia o código, procure, rode run_gates e responda no finish."

func systemPrompt(ws *workspace.Workspace, tools []mcpx.Tool, green, commands bool, instructions string, mapBudget int) string {
	var sb strings.Builder
	sb.WriteString(`Você é o agente de programação do Fábrica. Trabalhe em passos curtos e responda SEMPRE com um único objeto JSON:
{"thought": "por quê", "action": "<ação>", ...campos da ação}

Ações:
- list_files {path}: lista arquivos (path "." = projeto)
- read_file {path, start_line?}: lê com números de linha (400 por vez); num .zip lista o conteúdo, e "pacote.zip!pasta/arquivo" lê um arquivo de dentro
- search {query, path?}: procura texto
- edit_file {path, old, new}: troca o trecho exato old por new (old vazio = acrescenta no fim; arquivo novo se não existir). Leia antes.
- write_file {path, content}: grava o arquivo inteiro (prefira edit_file)
- run_gates {}: roda compilação e testes numa cópia com suas edições
- run_command {command}: roda um comando no projeto real (ex.: pip install -r requirements.txt) — o usuário aprova antes; para editar código use edit_file
- mcp_call {tool, args}: chama uma ferramenta externa (lista abaixo, quando houver)
- use_skill {skill}: lê as instruções de uma skill da lista SKILLS, só quando o pedido for exatamente o trabalho dela (ex.: escrever-testes só se pedirem testes). Na dúvida, não use; uma skill nunca é motivo para desistir do pedido
- finish {summary}: termina, com um resumo curto em português

Regras: leia antes de editar; mudanças mínimas; não remova nem enfraqueça testes; responda em português.
Antes de dizer que o projeto não tem código, rode list_files "." e olhe dentro das subpastas e dos .zip. Não termine sem fazer o que foi pedido só porque faltam testes: se não houver testes, trabalhe no código mesmo.
`)
	if green {
		sb.WriteString("MODO VERDE: só termine quando run_gates passar.\n")
	}
	fmt.Fprintf(&sb, "\nPROJETO: %s\n", ws.Root)
	if dirs := ws.Allowed(); len(dirs) > 0 {
		fmt.Fprintf(&sb, "Pastas extras permitidas (use caminho absoluto): %s\n", strings.Join(dirs, "; "))
	}
	sb.WriteString("Caminhos fora do projeto pedem permissão ao usuário uma vez.\n")
	// mapa do código (ideia do Aider): arquivos mais usados primeiro, com as definições
	sb.WriteString("\nMAPA DO CÓDIGO (arquivo: funções/classes principais):\n" + repomap.Build(ws.Root, mapBudget))
	if !commands {
		sb.WriteString("run_command está desligado nesta sessão.\n")
	}
	if len(tools) > 0 {
		sb.WriteString("\nFERRAMENTAS EXTERNAS (mcp_call). Navegador.* = robô que abre o navegador e clica " +
			"(use browser_navigate, depois browser_snapshot para ver os elementos e browser_click com target = o ref do elemento); " +
			"ReVa.* = Ghidra:\n")
		for i, t := range tools {
			if i >= 60 {
				sb.WriteString("[… mais ferramentas]\n")
				break
			}
			fmt.Fprintf(&sb, "- %s(%s): %s\n", t.FullName(), t.Params, t.Description)
		}
	}
	if strings.TrimSpace(instructions) != "" {
		sb.WriteString("\nINSTRUÇÕES DO PROJETO:\n" + clip(instructions, 6000) + "\n")
	}
	return sb.String()
}
