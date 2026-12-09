package main

import (
	"context"

	wr "github.com/wailsapp/wails/v2/pkg/runtime"

	"fabrica/internal/api"
	"fabrica/internal/config"
	"fabrica/internal/engine"
)

// App liga a tela (frontend/dist) ao Engine dentro da janela Wails.
// Os métodos que a tela chama vêm de api.API.
type App struct {
	*api.API
	ctx context.Context
}

func NewApp() *App { return &App{API: &api.API{}} }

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
	a.API.E = engine.New(config.Dir(), a)
	a.API.PickDir = func() string {
		dir, err := wr.OpenDirectoryDialog(ctx, wr.OpenDialogOptions{Title: "Abrir projeto"})
		if err != nil {
			return ""
		}
		return dir
	}
	a.API.PickZip = func() string {
		p, err := wr.OpenFileDialog(ctx, wr.OpenDialogOptions{Title: "Importar projeto .zip",
			Filters: []wr.FileFilter{{DisplayName: "Arquivo ZIP (*.zip)", Pattern: "*.zip"}}})
		if err != nil {
			return ""
		}
		return p
	}
	a.API.PickAttach = func() string {
		p, err := wr.OpenFileDialog(ctx, wr.OpenDialogOptions{Title: "Anexar arquivo"})
		if err != nil {
			return ""
		}
		return p
	}
	a.API.OpenURLFn = func(url string) { wr.BrowserOpenURL(ctx, url) }
	if p := a.E.Config().LastProject; p != "" {
		_ = a.E.OpenProject(p)
	}
}

func (a *App) shutdown(context.Context) { a.E.Close() }
