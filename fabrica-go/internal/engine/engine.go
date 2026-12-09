// Package engine junta tudo: projeto aberto, fila de tarefas do agente,
// aplicação automática com desfazer, chat e ferramentas MCP. A janela (Wails) e
// o terminal usam o mesmo Engine.
package engine

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"time"

	"fabrica/internal/agent"
	"fabrica/internal/agents"
	"fabrica/internal/ai"
	"fabrica/internal/checkpoint"
	"fabrica/internal/config"
	"fabrica/internal/convo"
	"fabrica/internal/gates"
	"fabrica/internal/gitx"
	"fabrica/internal/intent"
	"fabrica/internal/mcpx"
	"fabrica/internal/repomap"
	"fabrica/internal/schedule"
	"fabrica/internal/tasks"
	"fabrica/internal/uitest"
	"fabrica/internal/workspace"
	"fabrica/internal/ziputil"
)

// AnalyzePrefix marca a tarefa de análise (só leitura): perguntas sobre o estado do projeto.
const AnalyzePrefix = "ANÁLISE (só leitura; não altere arquivos). Leia os arquivos principais, rode run_gates e responda à pergunta com o que encontrou:\n"

const GreenGoal = "Faça todos os testes passarem sem remover nem enfraquecer testes."

const InitGoal = "Crie (ou atualize) o arquivo AGENTS.md na raiz do projeto: o que o projeto faz, " +
	"como rodar e testar, a estrutura de pastas e as convenções de código. Leia os arquivos principais antes. " +
	"Seja curto e objetivo."

// UI é o que a janela ou o terminal oferecem ao Engine.
type UI interface {
	Emit(event string, data any)    // "task", "tasks", "step", "chat", "chat_done", "gates", "notice", "status"
	Confirm(title, msg string) bool // pergunta sim/não (permissão de pasta)
}

type Engine struct {
	ui      UI
	store   *config.Store
	dataDir string
	Tasks   *tasks.Store
	cps     *checkpoint.Store
	MCP     *mcpx.Manager
	Sched   *schedule.Store
	Conv    *convo.Store

	mu        sync.Mutex
	cfg       config.Config
	ws        *workspace.Workspace
	client    *ai.Client
	cancels   map[string]runningTask // por tarefa — permite mais de uma rodando ao mesmo tempo (worktrees)
	chatLog   map[string][]ai.Message // por conversa
	history   map[string][]string     // por conversa: pedidos e respostas recentes, para dar contexto às tarefas
	wake      chan struct{}
	stop      chan struct{}
	closeOnce sync.Once

	parallelSem chan struct{}  // limita quantas tarefas em worktree rodam ao mesmo tempo
	parallelWG  sync.WaitGroup // para Close() esperar as tarefas em worktree terminarem
}

func New(dataDir string, ui UI) *Engine {
	st := config.NewStore(dataDir)
	e := &Engine{ui: ui, store: st, dataDir: dataDir, cfg: st.Load(),
		Tasks: tasks.Open(dataDir), cps: checkpoint.NewStore(dataDir),
		MCP: mcpx.NewManager(), Sched: schedule.Open(dataDir), Conv: convo.Open(dataDir),
		cancels: map[string]runningTask{}, chatLog: map[string][]ai.Message{}, history: map[string][]string{},
		parallelSem: make(chan struct{}, 6), // teto do config.Normalize
		wake: make(chan struct{}, 1), stop: make(chan struct{})}
	e.MCP.WorkDir = filepath.Join(dataDir, "mcp")
	e.ensureDesktopRobot()
	e.client = e.newClient()
	go e.worker()
	go e.scheduler()
	go e.MCP.Connect(context.Background(), e.mcpServers(e.cfg))
	return e
}

// scheduler confere a cada minuto se algum agendamento venceu e manda o pedido
// como se você tivesse digitado (do projeto dele, mesmo que outro esteja aberto).
func (e *Engine) scheduler() {
	t := time.NewTicker(time.Minute)
	defer t.Stop()
	for {
		select {
		case <-e.stop:
			return
		case now := <-t.C:
			for _, sc := range e.Sched.Due(now) {
				e.runScheduled(sc)
			}
		}
	}
}

// runScheduled dispara um agendamento vencido. O Fábrica é uma janela só, por
// isso um agendamento só roda enquanto o projeto dele está aberto na tela —
// como alguém digitando o pedido na hora certa. Agendamentos de projetos
// fechados ficam esperando e disparam na próxima vez que o projeto for aberto
// e o relógio bater de novo (nada é perdido, só adiado).
func (e *Engine) runScheduled(sc schedule.Schedule) {
	if e.Project() != sc.Project {
		return
	}
	conv := sc.Conv
	if conv == "" {
		conv = e.Conv.Default(sc.Project)
	}
	e.AddTaskFor(sc.Project, conv, "⏰ "+sc.Text, e.Config().GreenMode, e.withContext(conv, sc.Text))
}

func (e *Engine) newClient() *ai.Client {
	c := e.cfg
	return ai.New(ai.Options{BaseURL: c.BaseURL, Model: c.Model, APIKey: c.Key(),
		MaxTokens: c.MaxTokens, Temperature: c.Temperature, Timeout: time.Duration(c.TimeoutSec) * time.Second})
}

func (e *Engine) Config() config.Config {
	e.mu.Lock()
	defer e.mu.Unlock()
	return e.cfg
}

// SaveConfig grava as opções e reconecta IA e MCP.
// Choose troca o assistente e quem faz as tarefas, sem reconectar as ferramentas.
func (e *Engine) Choose(assistant, engineID string) error {
	if engineID != "" {
		if _, ok := agents.Find(engineID); !ok {
			return errors.New("esse agente não está instalado neste computador")
		}
	}
	e.mu.Lock()
	e.cfg.Assistant, e.cfg.Engine = assistant, engineID
	cfg := e.cfg
	e.mu.Unlock()
	return e.store.Save(cfg)
}

func (e *Engine) SaveConfig(c config.Config) error {
	c = config.Normalize(c)
	if err := e.store.Save(c); err != nil {
		return err
	}
	e.mu.Lock()
	e.cfg = c
	e.client = e.newClient()
	if e.ws != nil { // pastas permitidas podem ter mudado
		if ws, err := workspace.New(e.ws.Root, c.AllowedDirs, e.askFolder, e.allowFolder); err == nil {
			e.ws = ws
		}
	}
	e.mu.Unlock()
	go func() {
		e.MCP.Connect(context.Background(), e.mcpServers(c))
		e.ui.Emit("status", e.Status())
	}()
	return nil
}

// ----- projeto -----

func (e *Engine) Project() string {
	e.mu.Lock()
	defer e.mu.Unlock()
	if e.ws == nil {
		return ""
	}
	return e.ws.Root
}

// ImportZip descompacta um projeto .zip (com segurança) e abre a pasta criada.
func (e *Engine) ImportZip(zipPath string) (string, error) {
	cfg := e.Config()
	if err := os.MkdirAll(cfg.ProjectsFolder(), 0o755); err != nil {
		return "", err
	}
	dest, err := ziputil.Extract(zipPath, cfg.ProjectsFolder())
	if err != nil {
		return "", err
	}
	e.ui.Emit("notice", "ZIP importado em "+dest)
	return dest, e.OpenProject(dest)
}

func (e *Engine) OpenProject(path string) error {
	if st, err := os.Stat(path); err == nil && !st.IsDir() && ziputil.IsZip(path) {
		_, err := e.ImportZip(path)
		return err
	}
	cfg := e.Config()
	ws, err := workspace.New(path, cfg.AllowedDirs, e.askFolder, e.allowFolder)
	if err != nil {
		return err
	}
	e.mu.Lock()
	e.ws = ws
	e.cfg.LastProject = ws.Root
	e.cfg.Recent = addRecent(e.cfg.Recent, ws.Root)
	cfg = e.cfg
	e.mu.Unlock()
	_ = e.store.Save(cfg)
	e.unpackLonelyZips(ws.Root)
	e.ui.Emit("status", e.Status())
	if cfg.OnOpenInit && !fileExists(filepath.Join(ws.Root, "AGENTS.md")) {
		go func() {
			if e.client.Health(context.Background()) == nil && e.Project() == ws.Root {
				e.ui.Emit("notice", "Projeto novo para mim: vou escrever o AGENTS.md para entender ele melhor.")
				e.AddTask("Criar o AGENTS.md (resumo do projeto para a IA)", false, InitGoal)
			}
		}()
	}
	e.kick()
	return nil
}

func addRecent(list []string, p string) []string {
	out := []string{p}
	for _, x := range list {
		if !strings.EqualFold(x, p) && len(out) < 10 {
			out = append(out, x)
		}
	}
	return out
}

// CloseProject fecha o projeto aberto (o Fábrica deixa de abri-lo sozinho).
func (e *Engine) CloseProject() {
	e.Cancel()
	e.mu.Lock()
	e.ws = nil
	e.cfg.LastProject = ""
	cfg := e.cfg
	e.mu.Unlock()
	_ = e.store.Save(cfg)
	e.ui.Emit("status", e.Status())
}

// RemoveProject tira o projeto da lista de recentes e apaga as tarefas dele.
// Os arquivos do projeto no disco NÃO são apagados.
func (e *Engine) RemoveProject(path string) error {
	if strings.EqualFold(e.Project(), path) {
		e.CloseProject()
		// espera a tarefa cancelada sair, para poder apagá-la
		for i := 0; i < 100 && e.Status().Working; i++ {
			time.Sleep(20 * time.Millisecond)
		}
	}
	for _, t := range e.Tasks.List(path) {
		e.dropPending(t.ID)
	}
	e.Tasks.DeleteProject(path)
	e.Conv.DeleteProject(path)
	e.mu.Lock()
	var kept []string
	for _, x := range e.cfg.Recent {
		if !strings.EqualFold(x, path) {
			kept = append(kept, x)
		}
	}
	e.cfg.Recent = kept
	if strings.EqualFold(e.cfg.LastProject, path) {
		e.cfg.LastProject = ""
	}
	cfg := e.cfg
	e.mu.Unlock()
	e.ui.Emit("tasks", nil)
	return e.store.Save(cfg)
}

func fileExists(p string) bool { _, err := os.Stat(p); return err == nil }

func (e *Engine) askFolder(dir string) bool {
	return e.ui.Confirm("Pasta fora do projeto",
		fmt.Sprintf("A IA quer usar a pasta:\n\n%s\n\nPermitir? (vale para as próximas vezes; dá para tirar em Ajustes)", dir))
}

func (e *Engine) allowFolder(dir string) {
	e.mu.Lock()
	e.cfg.AllowedDirs = append(e.cfg.AllowedDirs, dir)
	cfg := e.cfg
	e.mu.Unlock()
	_ = e.store.Save(cfg)
	e.ui.Emit("notice", "Pasta permitida: "+dir)
}

type Status struct {
	Project string        `json:"project"`
	Conv    string        `json:"conv,omitempty"` // conversa ativa do projeto
	AI      string        `json:"ai"`
	Working bool          `json:"working"`
	Level   string        `json:"level"`
	MCP     []mcpx.Status `json:"mcp"`
	Warning string        `json:"warning,omitempty"`
}

// runningTask é uma tarefa em andamento: o projeto dela (para "trabalhando…"
// só acender quando é do projeto aberto na tela) e como cancelá-la.
type runningTask struct {
	project string
	cancel  context.CancelFunc
}

func (e *Engine) Status() Status {
	cfg := e.Config()
	project := e.Project()
	e.mu.Lock()
	working := false
	for _, r := range e.cancels {
		if r.project == project {
			working = true
			break
		}
	}
	e.mu.Unlock()
	st := Status{Project: project, Conv: e.ActiveConv(), AI: cfg.BaseURL, Working: working, Level: cfg.Level, MCP: e.MCP.Status()}
	for _, s := range cfg.MCP {
		if s.Enabled && s.URL != "" && samePort(s.URL, cfg.BaseURL) {
			st.Warning = fmt.Sprintf("O %s e a IA estão na mesma porta (%s). Mude a porta do ReVa no Ghidra "+
				"(Edit → Tool Options → ReVa) para 8090 ou a do llama-server.", s.Name, port(s.URL))
		}
	}
	return st
}

func port(u string) string {
	u = strings.TrimPrefix(strings.TrimPrefix(u, "http://"), "https://")
	host, _, _ := strings.Cut(u, "/")
	if _, p, ok := strings.Cut(host, ":"); ok {
		return p
	}
	return "80"
}

func samePort(a, b string) bool { return port(a) == port(b) }

// CheckAI testa a conexão com a IA e devolve uma mensagem amigável.
func (e *Engine) CheckAI() (bool, string) {
	if err := e.ensureAI(); err != nil {
		return false, err.Error()
	}
	e.mu.Lock()
	c := e.client
	e.mu.Unlock()
	return checkClient(c)
}

// CheckAIAt testa um endereço e modelo antes de salvar (botão "Testar conexão").
func (e *Engine) CheckAIAt(baseURL, model, key string) (bool, string) {
	return checkClient(ai.New(ai.Options{BaseURL: baseURL, Model: model, APIKey: key}))
}

// FindAI procura um servidor de IA nas portas conhecidas (para o botão Testar conexão).
func (e *Engine) FindAI() (name, url, model string, ok bool) { return probeAI(knownServers) }

func checkClient(c *ai.Client) (bool, string) {
	ctx, cancel := context.WithTimeout(context.Background(), 8*time.Second)
	defer cancel()
	m, err := c.Model(ctx)
	if err != nil {
		return false, err.Error()
	}
	return true, "IA conectada: " + m
}

// ----- pedidos -----

// Send interpreta o texto e faz o que foi pedido. Devolve o tipo de ação.
func (e *Engine) Send(text string) (string, error) {
	if handled, err := e.skillCommand(strings.TrimSpace(text)); handled {
		return "skill", err
	}
	in := intent.Detect(text)
	if e.Project() == "" && in.Kind != intent.Chat {
		return in.Kind, config.ErrNoProject
	}
	conv := e.activeConv()
	goal := e.withContext(conv, in.Text) // antes de registrar este pedido na conversa
	e.remember(conv, "Usuário", in.Text)
	switch in.Kind {
	case intent.Objective:
		e.AddTask(in.Text, e.Config().GreenMode, goal)
	case intent.Analyze:
		e.AddTask(in.Text, false, AnalyzePrefix+goal)
	case intent.FixTests:
		e.AddTask(in.Text, true, GreenGoal)
	case intent.Init:
		e.AddTask(in.Text, false, InitGoal)
	case intent.UITest:
		r, ok := uitest.Detect(e.Project())
		if !ok {
			return in.Kind, errors.New("não achei uma interface neste projeto (jogo pygame, janela Qt/tkinter, site ou programa .exe); " +
				"se for um site rodando, peça com o endereço, ex.: \"teste os botões do site em http://localhost:3000\"")
		}
		e.ui.Emit("notice", "Testes de tela: "+r.Name+" → "+r.Tool)
		e.AddTask(in.Text, true, r.Goal(in.Text))
	case intent.RunTests:
		go e.RunGates()
	case intent.Undo:
		return in.Kind, e.UndoLast(conv)
	case intent.Apply:
		if t, ok := e.lastWith(conv, tasks.Review); ok {
			return in.Kind, e.ApplyTask(t.ID)
		}
		return in.Kind, errors.New("não há mudança esperando revisão")
	case intent.Reject:
		if t, ok := e.lastWith(conv, tasks.Review); ok {
			return in.Kind, e.DiscardTask(t.ID)
		}
		return in.Kind, errors.New("não há mudança esperando revisão")
	case intent.Clear:
		n := e.Tasks.ClearFinishedConv(e.Project(), conv, e.Conv.Default(e.Project()))
		e.ui.Emit("notice", fmt.Sprintf("%d tarefa(s) encerrada(s) apagada(s).", n))
		e.ui.Emit("tasks", nil)
	default:
		go e.chat(conv, in.Text)
	}
	return in.Kind, nil
}

// ActiveConv devolve o id da conversa ativa do projeto aberto (cria
// "Conversa 1" se for a primeira vez). Sem projeto, devolve "" — não há onde guardar.
func (e *Engine) ActiveConv() string {
	if p := e.Project(); p != "" {
		return e.Conv.Ensure(p).ID
	}
	return ""
}

func (e *Engine) activeConv() string { return e.ActiveConv() }

func (e *Engine) lastWith(conv, status string) (tasks.Task, bool) {
	for _, t := range e.Tasks.ListConv(e.Project(), conv, e.Conv.Default(e.Project())) {
		if t.Status == status {
			return t, true
		}
	}
	return tasks.Task{}, false
}

func (e *Engine) chat(conv, text string) {
	if err := e.ensureAI(); err != nil {
		e.ui.Emit("chat_done", map[string]any{"error": err.Error()})
		return
	}
	sys := e.chatSystem(conv)
	e.mu.Lock()
	c := e.client
	log := append(e.chatLog[conv], ai.Message{Role: "user", Content: text})
	if len(log) > 12 {
		log = log[len(log)-12:]
	}
	e.chatLog[conv] = log
	msgs := append([]ai.Message{{Role: "system", Content: sys}}, log...)
	e.mu.Unlock()
	answer, err := c.Stream(context.Background(), msgs, func(p string) { e.ui.Emit("chat", p) })
	if err != nil {
		e.ui.Emit("chat_done", map[string]any{"error": err.Error()})
		return
	}
	e.remember(conv, "IA", answer)
	e.mu.Lock()
	e.chatLog[conv] = append(e.chatLog[conv], ai.Message{Role: "assistant", Content: answer})
	e.mu.Unlock()
	e.ui.Emit("chat_done", map[string]any{})
}

func (e *Engine) chatSystem(conv string) string {
	s := "Você é o assistente do Fábrica, um ambiente de programação com IA local. Responda em português, de forma curta e direta.\n" +
		"\"O projeto\", \"ele\", \"o jogo\" = o programa do usuário na pasta abaixo, não o Fábrica. " +
		"Responda só com o que está aqui; você não leu os arquivos inteiros nem rodou nada. Se a resposta depender disso, " +
		"diga e sugira escrever \"analise o projeto\" (a IA lê o código e roda os testes) — não invente pendências genéricas.\n" +
		"IMPORTANTE: nesta conversa você NÃO executa ferramentas. NUNCA ofereça \"listar arquivos\", \"ler o código\", " +
		"\"usar list_files\", \"rodar\" nada, nem peça para o usuário colar código. Se perguntarem os arquivos, use o MAPA DO CÓDIGO abaixo " +
		"(ele já é a lista dos arquivos). Para qualquer coisa que exija ler ou mudar o código, responda em uma linha: escreva \"analise o projeto\"."
	if e.ws != nil {
		s += "\nProjeto aberto: " + e.ws.Root
		if b, err := os.ReadFile(filepath.Join(e.ws.Root, "AGENTS.md")); err == nil {
			s += "\nResumo do projeto (AGENTS.md):\n" + string(b[:min(len(b), 4000)])
		}
		s += "\nMAPA DO CÓDIGO:\n" + repomap.Build(e.ws.Root, 3000)
		if rt := e.recentTasks(conv); len(rt) > 0 {
			s += "\nÚLTIMAS TAREFAS (o que a IA já fez ou analisou nesta conversa):\n" + strings.Join(rt, "\n")
		}
	}
	s += "\nPara mudar código, o usuário escreve um pedido começando com um verbo (ex.: \"adicione…\"); o agente faz e testa sozinho."
	return s
}

// ----- tarefas -----

// AddTask coloca um objetivo na fila, na conversa ativa (title é o que aparece na lista).
func (e *Engine) AddTask(title string, green bool, goal string) tasks.Task {
	return e.AddTaskFor(e.Project(), e.activeConv(), title, green, goal)
}

// AddTaskFor coloca um objetivo na fila de um projeto/conversa específicos
// (usado pelos agendamentos, que podem disparar com outro projeto aberto na tela).
func (e *Engine) AddTaskFor(project, conv, title string, green bool, goal string) tasks.Task {
	t := e.Tasks.AddConv(project, conv, title, green)
	cfg := e.Config()
	e.Tasks.Update(t.ID, func(x *tasks.Task) {
		if goal != title {
			x.Log = append(x.Log, "OBJETIVO: "+goal)
		}
		x.Engine, x.Assistant = cfg.Engine, cfg.Assistant
	})
	if conv != "" {
		e.Conv.Touch(conv)
	}
	nt, _ := e.Tasks.Get(t.ID)
	e.ui.Emit("task", nt)
	e.kick()
	return nt
}

func (e *Engine) kick() {
	select {
	case e.wake <- struct{}{}:
	default:
	}
}

func (e *Engine) worker() {
	for {
		select {
		case <-e.stop:
			return
		case _, ok := <-e.wake:
			if !ok {
				return
			}
		}
		for {
			select {
			case <-e.stop:
				return
			default:
			}
			project := e.Project()
			cfg := e.Config()
			parallelOK := cfg.MaxParallel > 1 && gitx.IsRepo(project)
			if project == "" {
				break
			}
			// só roda tarefas do projeto aberto; as de outros projetos (ex.: um
			// agendamento que disparou com outro projeto na tela) ficam na fila
			// esperando você abrir aquele projeto de novo, em vez de serem canceladas.
			t, ok := e.Tasks.ClaimNext(func(x tasks.Task) bool { return x.Project == project })
			if !ok {
				break
			}
			if parallelOK && t.Engine == "" {
				select {
				case e.parallelSem <- struct{}{}:
					e.parallelWG.Add(1)
					go func(t tasks.Task) {
						defer e.parallelWG.Done()
						defer func() { <-e.parallelSem }()
						e.runTaskIsolated(t)
						e.kick() // pode haver mais tarefas na fila esperando vaga
					}(t)
					continue
				default: // pool cheio agora: roda ao vivo mesmo, sem bloquear a fila
				}
			}
			e.runTask(t)
		}
	}
}

func goalOf(t tasks.Task) string {
	for _, l := range t.Log {
		if g, ok := strings.CutPrefix(l, "OBJETIVO: "); ok {
			return g
		}
	}
	return t.Goal
}

func (e *Engine) instructions(root string) string {
	var sb strings.Builder
	for _, n := range []string{"AGENTS.md", "CLAUDE.md", filepath.Join(".fabrica", "memoria.md")} {
		if b, err := os.ReadFile(filepath.Join(root, n)); err == nil {
			sb.WriteString(string(b))
			sb.WriteString("\n")
		}
	}
	return sb.String()
}

func (e *Engine) runTask(t tasks.Task) {
	ctx, cancel := context.WithCancel(context.Background())
	e.mu.Lock()
	e.cancels[t.ID] = runningTask{project: t.Project, cancel: cancel}
	ws, client, cfg := e.ws, e.client, e.cfg
	e.mu.Unlock()
	defer func() {
		cancel()
		e.mu.Lock()
		delete(e.cancels, t.ID)
		e.mu.Unlock()
		e.ui.Emit("status", e.Status())
	}()
	upd := func(fn func(*tasks.Task)) {
		if nt, ok := e.Tasks.Update(t.ID, fn); ok {
			e.ui.Emit("task", nt)
		}
	}
	upd(func(x *tasks.Task) { x.Status = tasks.Running })
	e.ui.Emit("status", e.Status())

	if t.Engine == "" { // os agentes externos usam a IA deles
		if err := e.ensureAI(); err != nil {
			upd(func(x *tasks.Task) { x.Status, x.Summary = tasks.Failed, err.Error() })
			return
		}
	}
	e.mu.Lock()
	client, cfg = e.client, e.cfg // ensureAI pode ter trocado o endereço
	e.mu.Unlock()
	res, ok := e.runSession(ctx, t, ws, client, cfg, upd)
	if !ok {
		return
	}
	e.finishTask(t, res, cfg, t.Project, upd)
}

// runTaskIsolated roda a tarefa num worktree (cópia isolada em git) do
// projeto, para poder trabalhar ao mesmo tempo que outras tarefas sem pisar
// no que elas estão editando. No fim, as mudanças são remontadas em cima da
// pasta real do projeto (finishTask), exatamente como se tivesse rodado nela.
// Só é chamada para o agente embutido (t.Engine == ""); os agentes externos
// continuam na pasta real, com a foto/restauração de sempre.
func (e *Engine) runTaskIsolated(t tasks.Task) {
	ctx, cancel := context.WithCancel(context.Background())
	e.mu.Lock()
	e.cancels[t.ID] = runningTask{project: t.Project, cancel: cancel}
	client, cfg := e.client, e.cfg
	e.mu.Unlock()
	defer func() {
		cancel()
		e.mu.Lock()
		delete(e.cancels, t.ID)
		e.mu.Unlock()
		e.ui.Emit("status", e.Status())
	}()
	upd := func(fn func(*tasks.Task)) {
		if nt, ok := e.Tasks.Update(t.ID, fn); ok {
			e.ui.Emit("task", nt)
		}
	}
	upd(func(x *tasks.Task) { x.Status = tasks.Running })
	e.ui.Emit("status", e.Status())

	dir, cleanup, err := gitx.Worktree(t.Project)
	if err != nil {
		upd(func(x *tasks.Task) { x.Status, x.Summary = tasks.Failed, "não consegui isolar uma cópia para rodar em paralelo: " + err.Error() })
		return
	}
	defer cleanup()
	ws, err := workspace.New(dir, cfg.AllowedDirs, nil, nil) // sem "ask": pastas fora do worktree são recusadas, não perguntadas
	if err != nil {
		upd(func(x *tasks.Task) { x.Status, x.Summary = tasks.Failed, err.Error() })
		return
	}

	if err := e.ensureAI(); err != nil {
		upd(func(x *tasks.Task) { x.Status, x.Summary = tasks.Failed, err.Error() })
		return
	}
	e.mu.Lock()
	client, cfg = e.client, e.cfg
	e.mu.Unlock()
	res, ok := e.runSession(ctx, t, ws, client, cfg, upd)
	if !ok {
		return
	}
	e.finishTask(t, res, cfg, t.Project, upd)
}

// runSession monta a sessão do agente (embutido ou externo) e roda a tarefa em
// ws — que pode ser a pasta real do projeto (tarefa ao vivo na tela) ou um
// worktree isolado (tarefa em paralelo). ok=false quer dizer que já tratou o
// erro (upd + status) e quem chamou deve só retornar, sem chamar finishTask.
func (e *Engine) runSession(ctx context.Context, t tasks.Task, ws *workspace.Workspace, client *ai.Client,
	cfg config.Config, upd func(func(*tasks.Task))) (agent.Result, bool) {
	ov := agent.NewOverlay(ws)
	var chatTools func(context.Context, []ai.Message, []ai.Tool) (ai.ToolCall, bool, string, error)
	if !cfg.NoNativeTools {
		chatTools = client.ChatTools
	}
	sess := &agent.Session{
		Chat:      client.ChatProgress,
		ChatTools: chatTools,
		Approve: func(cmd string) bool {
			return e.ui.Confirm("Rodar comando no projeto",
				fmt.Sprintf("A IA quer rodar no projeto:\n\n%s\n\nPermitir?", cmd))
		},
		Overlay:      ov,
		MCP:          e.MCP,
		Green:        t.Green,
		MaxSteps:     cfg.MaxSteps,
		CtxTokens:    cfg.ContextSize,
		Instructions: e.instructions(ws.Root) + e.assistant(t.Assistant).Instructions(),
		Skills:       e.activeSkills(),
		ReadOnly:     strings.HasPrefix(goalOf(t), AnalyzePrefix),
		OnEvent: func(ev agent.Event) {
			e.ui.Emit("step", map[string]any{"task": t.ID, "event": ev})
			if ev.Kind == "step" && ev.Step != nil {
				line := fmt.Sprintf("%d. %s %s", ev.Step.N, ev.Step.Action, ev.Step.Target)
				if !ev.Step.OK {
					line += " ✖"
				}
				out := ev.Step.Observation
				if len(out) > 3000 {
					out = out[:3000] + "\n[…]"
				}
				st := tasks.Step{N: ev.Step.N, Action: ev.Step.Action, Target: ev.Step.Target,
					Thought: ev.Step.Thought, OK: ev.Step.OK, Output: out}
				e.Tasks.Update(t.ID, func(x *tasks.Task) {
					x.Log = append(x.Log, line)
					if len(x.Steps) < 80 {
						x.Steps = append(x.Steps, st)
					}
				})
			}
		},
	}
	if t.Engine != "" {
		ag, found := agents.Find(t.Engine)
		if !found {
			upd(func(x *tasks.Task) {
				x.Status, x.Summary = tasks.Failed, "o agente "+t.Engine+" não está instalado neste computador (veja Ajustes → Motor)"
			})
			return agent.Result{}, false
		}
		ag, err := e.withSettingsModel(ag)
		if err != nil {
			upd(func(x *tasks.Task) { x.Status, x.Summary = tasks.Failed, err.Error() })
			return agent.Result{}, false
		}
		goal := goalOf(t)
		if rules := e.assistant(t.Assistant).Instructions(); rules != "" {
			goal = rules + "\n" + goal
		}
		return e.runExternal(ctx, ag, ws, goal, sess.ReadOnly, sess.OnEvent), true
	}
	return sess.Run(ctx, goalOf(t)), true
}

// finishTask trata o resultado de uma sessão (do agente embutido ou externo),
// seja ela a tarefa ao vivo na tela ou uma rodando num worktree isolado. root
// é a pasta REAL do projeto (não o worktree) — os caminhos das mudanças (que
// vêm relativos a onde a sessão rodou) são remontados em cima dela, para
// aplicar/commitar sempre no projeto de verdade.
func (e *Engine) finishTask(t tasks.Task, res agent.Result, cfg config.Config, root string, upd func(func(*tasks.Task))) {
	gatesText := "não executados"
	if res.GatesGreen != nil {
		gatesText = map[bool]string{true: "verdes", false: "com falhas"}[*res.GatesGreen]
	}
	var files []string
	var edits []checkpoint.Edit
	for _, c := range res.Changes {
		files = append(files, c.Rel)
		edits = append(edits, checkpoint.Edit{Path: filepath.Join(root, filepath.FromSlash(c.Rel)), Content: c.Content, Delete: c.Deleted})
	}
	switch {
	case res.Status == "cancelled":
		upd(func(x *tasks.Task) { x.Status, x.Summary = tasks.Cancelled, "cancelada por você" })
		return
	case len(edits) == 0:
		status := tasks.NoChanges
		if strings.HasPrefix(goalOf(t), AnalyzePrefix) && res.Status == "finished" {
			status = tasks.Answered
		}
		if res.Status == "error" {
			status = tasks.Failed
		}
		upd(func(x *tasks.Task) { x.Status, x.Summary, x.Gates = status, res.Summary, gatesText })
		return
	}
	e.setPending(t.ID, edits)
	upd(func(x *tasks.Task) {
		x.Summary, x.Diff, x.Files, x.Gates = res.Summary, res.Diff, files, gatesText
		x.Status = tasks.Review
	})
	gatesOK := res.GatesGreen == nil || *res.GatesGreen
	if cfg.Level == "automatico" && gatesOK && res.Status == "finished" {
		if err := e.ApplyTask(t.ID); err != nil {
			upd(func(x *tasks.Task) { x.Summary += " (não consegui aplicar: " + err.Error() + ")" })
		}
	} else if !gatesOK {
		upd(func(x *tasks.Task) { x.Summary += " — os testes ainda falham; revise antes de aplicar." })
	}
}

// As mudanças de uma tarefa "para revisar" ficam gravadas em disco, para
// continuarem disponíveis depois de fechar o programa.
func (e *Engine) pendingPath(id string) string {
	return filepath.Join(e.dataDir, "pendentes", id+".json")
}

func (e *Engine) setPending(id string, edits []checkpoint.Edit) {
	_ = os.MkdirAll(filepath.Dir(e.pendingPath(id)), 0o755)
	if b, err := json.Marshal(edits); err == nil {
		_ = os.WriteFile(e.pendingPath(id), b, 0o644)
	}
}

func (e *Engine) loadPending(id string) ([]checkpoint.Edit, bool) {
	b, err := os.ReadFile(e.pendingPath(id))
	if err != nil {
		return nil, false
	}
	var edits []checkpoint.Edit
	return edits, json.Unmarshal(b, &edits) == nil && len(edits) > 0
}

func (e *Engine) dropPending(id string) { _ = os.Remove(e.pendingPath(id)) }

// ApplyTask grava as mudanças de uma tarefa em revisão (com checkpoint).
func (e *Engine) ApplyTask(id string) error {
	edits, ok := e.loadPending(id)
	if !ok {
		return errors.New("não encontrei as mudanças desta tarefa")
	}
	t, _ := e.Tasks.Get(id)
	cp, err := e.cps.Apply(t.Goal, edits)
	if err != nil {
		return err
	}
	e.dropPending(id)
	commit := e.autoCommit(t, edits)
	nt, _ := e.Tasks.Update(id, func(x *tasks.Task) { x.Status, x.Checkpoint, x.Commit = tasks.Applied, cp, commit })
	e.ui.Emit("task", nt)
	return nil
}

// autoCommit grava no git só os arquivos da tarefa (se o projeto usa git e a
// opção está ligada). Devolve o hash curto ou "".
func (e *Engine) autoCommit(t tasks.Task, edits []checkpoint.Edit) string {
	root := t.Project // não e.Project(): pode ter mudado de projeto na tela desde que a tarefa rodou
	if root == "" || !e.Config().AutoCommit || !gitx.IsRepo(root) {
		return ""
	}
	var files []string
	for _, ed := range edits {
		files = append(files, ed.Path)
	}
	title := t.Goal
	if r := []rune(title); len(r) > 68 {
		title = string(r[:68]) + "…"
	}
	msg := "fabrica: " + title
	if t.Summary != "" {
		msg += "\n\n" + t.Summary
	}
	hash, err := gitx.Commit(root, files, msg)
	if err != nil {
		e.ui.Emit("notice", "Aplicado, mas o commit no git falhou: "+err.Error())
		return ""
	}
	return hash
}

func (e *Engine) DiscardTask(id string) error {
	e.dropPending(id)
	nt, ok := e.Tasks.Update(id, func(x *tasks.Task) { x.Status, x.Summary = tasks.Cancelled, "mudança descartada" })
	if ok {
		e.ui.Emit("task", nt)
	}
	return nil
}

// UndoTask desfaz uma tarefa aplicada.
func (e *Engine) UndoTask(id string) error {
	t, ok := e.Tasks.Get(id)
	if !ok || t.Checkpoint == "" || t.Status != tasks.Applied {
		return errors.New("esta tarefa não tem mudanças aplicadas para desfazer")
	}
	reverted := false
	if t.Commit != "" { // com git: desfaz com um commit de reversão (o histórico fica)
		// t.Project, não e.Project(): a tela pode estar em outro projeto agora
		if err := gitx.Revert(t.Project, t.Commit); err == nil {
			reverted = true
		} else {
			e.ui.Emit("notice", "git revert não deu certo ("+err.Error()+"); voltando os arquivos pela cópia de segurança.")
		}
	}
	if !reverted {
		if err := e.cps.Rollback(t.Checkpoint); err != nil {
			return err
		}
	}
	nt, _ := e.Tasks.Update(id, func(x *tasks.Task) { x.Status = tasks.Undone })
	e.ui.Emit("task", nt)
	return nil
}

// UndoLast desfaz a última tarefa aplicada no projeto.
func (e *Engine) UndoLast(conv string) error {
	if t, ok := e.lastWith(conv, tasks.Applied); ok {
		return e.UndoTask(t.ID)
	}
	return errors.New("nada para desfazer")
}

// DeleteTask apaga a tarefa da lista (e cancela se estiver na fila).
func (e *Engine) DeleteTask(id string) error {
	e.dropPending(id)
	if !e.Tasks.Delete(id) {
		return errors.New("pare a tarefa antes de apagar")
	}
	e.ui.Emit("tasks", nil)
	return nil
}

// ReadFile devolve o conteúdo de um arquivo do projeto (ou de pasta permitida) para a tela.
// ProjectFiles lista os arquivos do projeto (até 2000), para o painel lateral.
func (e *Engine) ProjectFiles() ([]string, bool) {
	e.mu.Lock()
	ws := e.ws
	e.mu.Unlock()
	if ws == nil {
		return nil, false
	}
	return ws.ListFiles(ws.Root, 2000)
}

func (e *Engine) ReadFile(rel string) (string, error) {
	e.mu.Lock()
	ws := e.ws
	e.mu.Unlock()
	if ws == nil {
		return "", config.ErrNoProject
	}
	if zp, inner, ok := ziputil.Split(rel); ok {
		zabs, err := ws.ResolveNoAsk(zp)
		if err != nil {
			return "", err
		}
		return ziputil.Read(zabs, inner)
	}
	abs, err := ws.ResolveNoAsk(rel)
	if err != nil {
		return "", err
	}
	if ziputil.IsZip(abs) {
		return ziputil.List(abs)
	}
	st, err := os.Stat(abs)
	if err != nil {
		return "", fmt.Errorf("arquivo não existe (ainda não aplicado?): %s", rel)
	}
	if st.Size() > 1<<20 {
		return "", fmt.Errorf("arquivo grande demais para mostrar (%d KB)", st.Size()/1024)
	}
	b, err := os.ReadFile(abs)
	if err != nil {
		return "", err
	}
	if bytes.IndexByte(b[:min(len(b), 8000)], 0) >= 0 {
		return "", errors.New("arquivo binário")
	}
	return string(b), nil
}

// ClearFinished apaga as tarefas encerradas da conversa ativa.
func (e *Engine) ClearFinished() int {
	n := e.Tasks.ClearFinishedConv(e.Project(), e.activeConv(), e.Conv.Default(e.Project()))
	e.ui.Emit("tasks", nil)
	return n
}

// Cancel para a(s) tarefa(s) em andamento do projeto aberto na tela (tarefas
// em worktree de outro projeto, deixado para trás, continuam até terminar).
func (e *Engine) Cancel() {
	project := e.Project()
	e.mu.Lock()
	var cancels []context.CancelFunc
	for _, r := range e.cancels {
		if r.project == project {
			cancels = append(cancels, r.cancel)
		}
	}
	e.mu.Unlock()
	for _, c := range cancels {
		c()
	}
}

// RunGates roda os testes do projeto agora e emite "gates".
func (e *Engine) RunGates() []gates.Result {
	root := e.Project()
	if root == "" {
		return nil
	}
	e.ui.Emit("notice", "Rodando os testes…")
	rs, err := gates.Run(context.Background(), root, nil, 3*time.Minute, nil)
	if err != nil {
		e.ui.Emit("notice", "Erro ao rodar os testes: "+err.Error())
		return nil
	}
	e.ui.Emit("gates", rs)
	if len(rs) > 0 && !gates.AllOK(rs) && e.Config().AutoFixGate {
		busy := false
		for _, t := range e.Tasks.List(e.Project()) { // qualquer conversa: não duplica a correção
			if t.Status == tasks.Running {
				busy = true
				break
			}
		}
		if !busy {
			e.AddTask("Corrigir os testes que falharam", true, GreenGoal)
		}
	}
	return rs
}

func (e *Engine) Close() {
	e.closeOnce.Do(func() { close(e.stop) })
	e.cancelAll()
	e.parallelWG.Wait()
	e.MCP.CloseAll()
}

// cancelAll para toda tarefa em andamento, de qualquer projeto (usado ao
// fechar o motor; Cancel(), o botão "Parar" da tela, só mexe no projeto aberto).
func (e *Engine) cancelAll() {
	e.mu.Lock()
	var cancels []context.CancelFunc
	for _, r := range e.cancels {
		cancels = append(cancels, r.cancel)
	}
	e.mu.Unlock()
	for _, c := range cancels {
		c()
	}
}
