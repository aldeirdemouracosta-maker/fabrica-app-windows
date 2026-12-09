// Package api é o que a tela chama. A janela (Wails) e o modo navegador
// (fabrica-web) usam estes mesmos métodos, então testar um testa o outro.
package api

import (
	"bytes"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"time"

	"fabrica/internal/config"
	"fabrica/internal/convo"
	"fabrica/internal/engine"
	"fabrica/internal/envcheck"
	"fabrica/internal/gates"
	"fabrica/internal/schedule"
	"fabrica/internal/tasks"
)

type API struct {
	E          *engine.Engine
	PickDir    func() string // diálogo "escolher pasta"
	PickZip    func() string // diálogo "escolher arquivo .zip"
	PickAttach func() string // diálogo "escolher um arquivo para anexar" (qualquer tipo)
	// OpenURLFn abre um link no navegador do sistema.
	OpenURLFn func(url string)
}

type State struct {
	Status engine.Status `json:"status"`
	Tasks  []tasks.Task  `json:"tasks"`
	Config config.Config `json:"config"`
}

func errText(err error) string {
	if err == nil {
		return ""
	}
	return err.Error()
}

// State: status, config e as tarefas da CONVERSA ATIVA (não todas as do projeto).
func (a *API) State() State {
	proj := a.E.Project()
	conv := a.E.ActiveConv()
	return State{Status: a.E.Status(), Tasks: a.E.Tasks.ListConv(proj, conv, a.E.Conv.Default(proj)), Config: a.E.Config()}
}

// Conversations: as conversas do projeto aberto, mais recente primeiro.
func (a *API) Conversations() []convo.Conversation { return a.E.Conv.List(a.E.Project()) }

// NewConversation cria uma conversa nova (title vazio = "Conversa N") e a torna ativa.
func (a *API) NewConversation(title string) map[string]any {
	if a.E.Project() == "" {
		return map[string]any{"error": "abra um projeto primeiro"}
	}
	c := a.E.Conv.Create(a.E.Project(), title)
	return map[string]any{"conversation": c}
}

// SwitchConversation troca a conversa ativa do projeto aberto.
func (a *API) SwitchConversation(id string) string {
	return errText(a.E.Conv.Switch(a.E.Project(), id))
}

func (a *API) RenameConversation(id, title string) string { return errText(a.E.Conv.Rename(id, title)) }

// DeleteConversation apaga uma conversa e as tarefas dela; devolve a que ficou ativa.
func (a *API) DeleteConversation(id string) map[string]any {
	next, err := a.E.Conv.Delete(a.E.Project(), id)
	if err != nil {
		return map[string]any{"error": err.Error()}
	}
	a.E.Tasks.DeleteConv(a.E.Project(), id, a.E.Conv.Default(a.E.Project()))
	return map[string]any{"conversation": next}
}

// Send devolve o tipo do pedido e um erro em texto ("" = ok).
func (a *API) Send(text string) map[string]string {
	kind, err := a.E.Send(text)
	return map[string]string{"kind": kind, "error": errText(err)}
}

func (a *API) PickProject() string {
	if a.PickDir == nil {
		return ""
	}
	if dir := a.PickDir(); dir != "" {
		return a.OpenProject(dir)
	}
	return ""
}

func (a *API) OpenProject(dir string) string { return errText(a.E.OpenProject(dir)) }

// ImportZip pede um .zip, descompacta numa pasta nova e abre como projeto.
func (a *API) ImportZip() string {
	if a.PickZip == nil {
		return ""
	}
	if p := a.PickZip(); p != "" {
		_, err := a.E.ImportZip(p)
		return errText(err)
	}
	return ""
}
func (a *API) CloseProject()                     { a.E.CloseProject() }
func (a *API) RemoveProject(dir string) string   { return errText(a.E.RemoveProject(dir)) }
func (a *API) ApplyTask(id string) string        { return errText(a.E.ApplyTask(id)) }
func (a *API) DiscardTask(id string) string      { return errText(a.E.DiscardTask(id)) }
func (a *API) UndoTask(id string) string         { return errText(a.E.UndoTask(id)) }
func (a *API) DeleteTask(id string) string       { return errText(a.E.DeleteTask(id)) }
func (a *API) ClearFinished() int                { return a.E.ClearFinished() }
func (a *API) Cancel()                           { a.E.Cancel() }
func (a *API) RunGates() []gates.Result          { return a.E.RunGates() }
func (a *API) SaveConfig(c config.Config) string { return errText(a.E.SaveConfig(c)) }

// CheckEnvironment olha o que está instalado na máquina (IA local, robô de
// desktop, Playwright, navegador, agentes externos) e devolve pronto para a tela.
func (a *API) CheckEnvironment() envcheck.Report { return envcheck.Run() }

// ProjectFiles: a lista de arquivos do projeto, para o painel lateral.
func (a *API) ProjectFiles() map[string]any {
	files, truncated := a.E.ProjectFiles()
	return map[string]any{"files": files, "truncated": truncated}
}

// ReadFile mostra um arquivo do projeto: {"text": ..., "error": ...}.
func (a *API) ReadFile(rel string) map[string]string {
	text, err := a.E.ReadFile(rel)
	return map[string]string{"text": text, "error": errText(err)}
}

func (a *API) CheckAI() map[string]any {
	ok, msg := a.E.CheckAI()
	return map[string]any{"ok": ok, "message": msg}
}

// CheckAIAt testa o endereço digitado nos Ajustes, antes de salvar.
// Se o endereço não responde, procura nas portas conhecidas e devolve "found".
func (a *API) CheckAIAt(baseURL, model, key string, local bool) map[string]any {
	ok, msg := a.E.CheckAIAt(baseURL, model, key)
	out := map[string]any{"ok": ok, "message": msg}
	if !ok && local {
		if name, url, m, found := a.E.FindAI(); found {
			out["found"] = map[string]string{"name": name, "url": url, "model": m}
		} else {
			out["message"] = "Nenhuma IA respondendo neste computador. Procurei o llama-server (8080), LM Studio (1234), " +
				"Ollama (11434), Jan (1337) e KoboldCpp (5001). Abra um deles com um modelo carregado e teste de novo."
		}
	}
	return out
}

// ListModels: modelos do servidor no endereço dado (para escolher no Ajustes).
func (a *API) ListModels(baseURL, key string) map[string]any {
	models, auto, err := a.E.ListModels(baseURL, key)
	return map[string]any{"models": models, "auto": auto, "error": errText(err)}
}

// Skills: skills (com origem e se estão ligadas) e plugins instalados.
func (a *API) Skills() map[string]any {
	s, p := a.E.Skills()
	return map[string]any{"skills": s, "plugins": p}
}

// InstallSkills instala de um link do GitHub, .zip ou pasta.
func (a *API) InstallSkills(src string) map[string]any {
	res, err := a.E.InstallSkills(src)
	return map[string]any{"installed": res, "error": errText(err)}
}

func (a *API) RemoveSkill(name string) string         { return errText(a.E.RemoveSkill(name)) }
func (a *API) SetEnabled(name string, on bool) string { return errText(a.E.SetEnabled(name, on)) }

// Choices: o que aparece no botão do compositor — assistentes, quem faz a
// tarefa (o Fábrica ou um agente de terminal instalado) e os /comandos.
func (a *API) Choices() map[string]any {
	cfg := a.E.Config()
	var cmds []map[string]string
	for _, c := range a.E.Commands() {
		cmds = append(cmds, map[string]string{"name": c.Name, "description": c.Description, "hint": c.Hint})
	}
	sk, _ := a.E.Skills()
	for _, s := range sk {
		if s.Enabled {
			cmds = append(cmds, map[string]string{"name": s.Name, "description": s.Description})
		}
	}
	return map[string]any{
		"assistants": a.E.Assistants(), "agents": a.E.Agents(), "commands": cmds,
		"assistant": cfg.Assistant, "engine": cfg.Engine,
	}
}

// Choose troca o assistente e quem faz as tarefas ("" = o Fábrica).
func (a *API) Choose(assistant, engine string) string {
	return errText(a.E.Choose(assistant, engine))
}

// PickZipPath só escolhe um .zip e devolve o caminho (para instalar skills).
func (a *API) PickZipPath() string {
	if a.PickZip == nil {
		return ""
	}
	return a.PickZip()
}

// PickAttachmentPath abre o diálogo "escolher arquivo" (qualquer tipo).
func (a *API) PickAttachmentPath() string {
	if a.PickAttach == nil {
		return ""
	}
	return a.PickAttach()
}

// maxAttach: até aqui o conteúdo do arquivo entra inteiro no pedido; acima
// disso, só o caminho e o tamanho (o agente lê sozinho se o arquivo estiver
// dentro do projeto; fora dele, precisaria de permissão, como qualquer pasta externa).
const maxAttach = 150_000 // ~150 KB: cabe com folga até em modelos locais pequenos

// ReadAttachment lê um arquivo anexado pelo caminho (de fora ou de dentro do
// projeto) e devolve {"name","text","binary","tooBig","size","error"} para a
// tela montar o pedido com o conteúdo junto.
func (a *API) ReadAttachment(path string) map[string]any {
	st, err := os.Stat(path)
	if err != nil {
		return map[string]any{"error": "não encontrei o arquivo: " + err.Error()}
	}
	if st.IsDir() {
		return map[string]any{"error": "isso é uma pasta, não um arquivo"}
	}
	name := filepath.Base(path)
	if st.Size() > maxAttach {
		return map[string]any{"name": name, "size": st.Size(), "tooBig": true}
	}
	b, err := os.ReadFile(path)
	if err != nil {
		return map[string]any{"error": "não consegui ler o arquivo: " + err.Error()}
	}
	if bytes.IndexByte(b, 0) >= 0 { // tem byte nulo: não é texto
		return map[string]any{"name": name, "size": st.Size(), "binary": true}
	}
	return map[string]any{"name": name, "size": st.Size(), "text": string(b)}
}

// Schedules: os agendamentos do projeto aberto.
func (a *API) Schedules() []schedule.Schedule { return a.E.Sched.List(a.E.Project()) }

// AddSchedule cria um agendamento no projeto aberto.
//
//	kind: "cron" (campo cron de 5 posições), "interval" (minutes) ou "once" (atRFC3339).
func (a *API) AddSchedule(text, kind, cron string, minutes int, atRFC3339 string) map[string]string {
	if a.E.Project() == "" {
		return map[string]string{"error": "abra um projeto primeiro"}
	}
	var at time.Time
	if kind == string(schedule.Once) {
		t, err := time.Parse(time.RFC3339, atRFC3339)
		if err != nil {
			return map[string]string{"error": "data inválida"}
		}
		at = t
	}
	_, err := a.E.Sched.Add(a.E.Project(), a.E.ActiveConv(), text, schedule.Kind(kind), cron, minutes, at)
	return map[string]string{"error": errText(err)}
}

func (a *API) RemoveSchedule(id string) string { return errText(a.E.Sched.Remove(id)) }
func (a *API) SetScheduleEnabled(id string, on bool) string {
	return errText(a.E.Sched.SetEnabled(id, on))
}

// Providers: a lista de provedores de IA para os Ajustes.
func (a *API) Providers() []config.Provider { return config.Providers }

// OpenURL abre um endereço no navegador (ex.: página da chave de API).
func (a *API) OpenURL(url string) {
	if a.OpenURLFn != nil && (strings.HasPrefix(url, "https://") || strings.HasPrefix(url, "http://")) {
		a.OpenURLFn(url)
	}
}

// OpenFolder abre a pasta do projeto no explorador de arquivos.
func (a *API) OpenFolder() {
	p := a.E.Project()
	if p == "" {
		return
	}
	switch runtime.GOOS {
	case "windows":
		_ = exec.Command("explorer", p).Start()
	case "darwin":
		_ = exec.Command("open", p).Start()
	default:
		_ = exec.Command("xdg-open", p).Start()
	}
}
