// Fábrica: ambiente de programação com IA local (janela Wails).
// Compilar no Windows:  go build -tags desktop,production -ldflags "-H windowsgui" -o Fabrica.exe .
package main

import (
	"embed"
	"log"

	"github.com/wailsapp/wails/v2"
	"github.com/wailsapp/wails/v2/pkg/options"
	"github.com/wailsapp/wails/v2/pkg/options/assetserver"
)

//go:embed all:frontend/dist
var assets embed.FS

func main() {
	app := NewApp()
	err := wails.Run(&options.App{
		Title:            "Fábrica",
		Width:            1180,
		Height:           800,
		MinWidth:         720,
		MinHeight:        520,
		BackgroundColour: &options.RGBA{R: 11, G: 17, B: 23, A: 1},
		AssetServer:      &assetserver.Options{Assets: assets},
		OnStartup:        app.startup,
		OnShutdown:       app.shutdown,
		Bind:             []interface{}{app},
	})
	if err != nil {
		log.Fatal(err)
	}
}
