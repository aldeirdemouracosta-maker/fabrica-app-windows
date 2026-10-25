package main

import (
	"context"
	"os/exec"
	"runtime"

	wr "github.com/wailsapp/wails/v2/pkg/runtime"

	"fabrica/internal/config"
	"fabrica/internal/engine"
	"fabrica/internal/gates"
	"fabrica/internal/tasks"
)

// App é a ponte entre a tela (frontend/dist) e o Engine.
type App struct {
	ctx context.Context
	e   *engine.Engine
}

func NewApp() *App { return &App{} }

func (a *App) Emit(ev string, data any) {
	if a.ctx != nil {
		wr.EventsEmit(a.ctx, ev, data)
	}
}

func (a *App) Confirm(title, msg string) bool {
	res, err := wr.MessageDialog(a.ctx, wr.MessageDialogOptions{
		Type: wr.QuestionDialog, Title: title, Message: msg,
		Buttons: []string{"Permitir", "Não"}, DefaultButton: "Permitir", CancelButton: "Não",
	})
	return err == nil && (res == "Permitir" || res == "Yes" || res == "Ok")
}

func (a *App) startup(ctx context.Context) {
	a.ctx = ctx
	a.e = engine.New(config.Dir(), a)
	if p := a.e.Config().LastProject; p != "" {
		_ = a.e.OpenProject(p)
	}
}

func (a *App) shutdown(context.Context) { a.e.Close() }

type State struct {
	Status engine.Status `json:"status"`
	Tasks  []tasks.Task  `json:"tasks"`
	Config config.Config `json:"config"`
}

func (a *App) State() State {
	return State{Status: a.e.Status(), Tasks: a.e.Tasks.List(a.e.Project()), Config: a.e.Config()}
}

func errText(err error) string {
	if err == nil {
		return ""
	}
	return err.Error()
}

// Send devolve o tipo do pedido e um erro em texto ("" = ok).
func (a *App) Send(text string) map[string]string {
	kind, err := a.e.Send(text)
	return map[string]string{"kind": kind, "error": errText(err)}
}

func (a *App) PickProject() string {
	dir, err := wr.OpenDirectoryDialog(a.ctx, wr.OpenDialogOptions{Title: "Abrir projeto"})
	if err != nil || dir == "" {
		return ""
	}
	return a.OpenProject(dir)
}

func (a *App) OpenProject(dir string) string     { return errText(a.e.OpenProject(dir)) }
func (a *App) CloseProject()                     { a.e.CloseProject() }
func (a *App) RemoveProject(dir string) string   { return errText(a.e.RemoveProject(dir)) }
func (a *App) ApplyTask(id string) string        { return errText(a.e.ApplyTask(id)) }
func (a *App) DiscardTask(id string) string      { return errText(a.e.DiscardTask(id)) }
func (a *App) UndoTask(id string) string         { return errText(a.e.UndoTask(id)) }
func (a *App) DeleteTask(id string) string       { return errText(a.e.DeleteTask(id)) }
func (a *App) ClearFinished() int                { return a.e.ClearFinished() }
func (a *App) Cancel()                           { a.e.Cancel() }
func (a *App) RunGates() []gates.Result          { return a.e.RunGates() }
func (a *App) SaveConfig(c config.Config) string { return errText(a.e.SaveConfig(c)) }

// ReadFile mostra um arquivo do projeto: {"text": ..., "error": ...}.
func (a *App) ReadFile(rel string) map[string]string {
	text, err := a.e.ReadFile(rel)
	return map[string]string{"text": text, "error": errText(err)}
}

func (a *App) CheckAI() map[string]any {
	ok, msg := a.e.CheckAI()
	return map[string]any{"ok": ok, "message": msg}
}

// OpenFolder abre a pasta do projeto no explorador de arquivos.
func (a *App) OpenFolder() {
	p := a.e.Project()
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
