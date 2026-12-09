// Package deskwin é o robô de tela para programas de janela do Windows (.exe):
// um servidor MCP em Python (pywinauto) que o Fábrica pluga igual ao Navegador
// (Playwright). Abre o programa, lê a árvore de controles, clica, digita e tira
// print. Só opera de verdade no Windows com pywinauto instalado.
package deskwin

import (
	_ "embed"
	"os"
	"path/filepath"
	"runtime"

	"fabrica/internal/config"
)

//go:embed desktop_win.py
var script []byte

// Name é o nome do servidor MCP (para a liberação por contexto e os Ajustes).
const Name = "DesktopWin"

// Materialize grava o servidor em disco e devolve o caminho do script.
func Materialize(dir string) (string, error) {
	if err := os.MkdirAll(dir, 0o755); err != nil {
		return "", err
	}
	path := filepath.Join(dir, "desktop_win.py")
	if err := os.WriteFile(path, script, 0o644); err != nil {
		return "", err
	}
	return path, nil
}

// Server devolve a config do servidor MCP apontando o Python para o script.
// Vem desligado: o usuário liga nos Ajustes, como o Navegador.
func Server(scriptPath string) config.MCPServer {
	py := "python"
	if runtime.GOOS != "windows" {
		py = "python3"
	}
	return config.MCPServer{Name: Name, Command: py, Args: []string{scriptPath}}
}
