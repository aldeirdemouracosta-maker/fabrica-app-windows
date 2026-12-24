// Package visual é o robô de tela que OLHA o programa: um servidor MCP em
// Node.js que usa o Midscene.js (MIT) com um modelo de visão que você hospeda
// (Qwen-VL, UI-TARS 1.0…). Complementa o Navegador (Playwright), que depende
// da estrutura da página: este acha o botão pela aparência no print.
package visual

import (
	_ "embed"
	"os"
	"path/filepath"

	"fabrica/internal/config"
)

//go:embed visual_mcp.mjs
var script []byte

// Name é o nome do servidor MCP (liberação por contexto e Ajustes).
const Name = "Midscene"

// Materialize grava o servidor em disco e devolve o caminho do script.
func Materialize(dir string) (string, error) {
	if err := os.MkdirAll(dir, 0o755); err != nil {
		return "", err
	}
	path := filepath.Join(dir, "visual_mcp.mjs")
	if err := os.WriteFile(path, script, 0o644); err != nil {
		return "", err
	}
	return path, nil
}

// Server devolve a config do servidor (desligado: o usuário liga nos Ajustes).
func Server(scriptPath string) config.MCPServer {
	return config.MCPServer{Name: Name, Command: "node", Args: []string{scriptPath}}
}
