// Package desklinux é o robô de tela para programas de janela do Linux: um
// servidor MCP em Python (dogtail/AT-SPI) que o Fábrica pluga igual ao robô do
// Windows. Abre o programa, lê a árvore de controles, clica, digita e tira
// print. Só opera de verdade no Linux com dogtail e acessibilidade ligada.
package desklinux

import (
	_ "embed"
	"os"
	"path/filepath"

	"fabrica/internal/config"
)

//go:embed desktop_linux.py
var script []byte

// Name é o nome do servidor MCP (para a liberação por contexto e os Ajustes).
const Name = "DesktopLinux"

// Materialize grava o servidor em disco e devolve o caminho do script.
func Materialize(dir string) (string, error) {
	if err := os.MkdirAll(dir, 0o755); err != nil {
		return "", err
	}
	path := filepath.Join(dir, "desktop_linux.py")
	if err := os.WriteFile(path, script, 0o644); err != nil {
		return "", err
	}
	return path, nil
}

// Server devolve a config do servidor MCP apontando o Python para o script.
// Vem desligado: o usuário liga nos Ajustes, como o Navegador.
func Server(scriptPath string) config.MCPServer {
	return config.MCPServer{Name: Name, Command: "python3", Args: []string{scriptPath}}
}
