// Package strixaudit é a auditoria de segurança dos programas feitos no Fábrica:
// um servidor MCP em Node.js que chama o Strix (Apache-2.0, usestrix/strix) —
// agentes de IA que rodam o programa num sandbox Docker, tentam achar falhas e
// provam cada uma. Só audita o que é do próprio usuário: pasta do projeto ou
// endereço local; alvos de terceiros são recusados pelo servidor.
package strixaudit

import (
	_ "embed"
	"os"
	"path/filepath"

	"fabrica/internal/config"
)

//go:embed strix_mcp.mjs
var script []byte

// Name é o nome do servidor MCP (liberação por contexto e Ajustes).
const Name = "Strix"

// Materialize grava o servidor em disco e devolve o caminho do script.
func Materialize(dir string) (string, error) {
	if err := os.MkdirAll(dir, 0o755); err != nil {
		return "", err
	}
	path := filepath.Join(dir, "strix_mcp.mjs")
	if err := os.WriteFile(path, script, 0o644); err != nil {
		return "", err
	}
	return path, nil
}

// Server devolve a config do servidor (desligado: o usuário liga nos Ajustes).
func Server(scriptPath string) config.MCPServer {
	return config.MCPServer{Name: Name, Command: "node", Args: []string{scriptPath}}
}
