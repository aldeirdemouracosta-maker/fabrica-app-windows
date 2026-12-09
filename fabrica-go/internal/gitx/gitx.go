// Package gitx faz o commit automático das mudanças aplicadas (ideia do Aider),
// usando o git instalado. Só os arquivos da tarefa entram no commit.
package gitx

import (
	"bytes"
	"errors"
	"fmt"
	"os/exec"
	"path/filepath"
	"strings"
)

func run(dir string, args ...string) (string, error) {
	cmd := exec.Command("git", args...)
	cmd.Dir = dir
	hideConsole(cmd)
	var out bytes.Buffer
	cmd.Stdout, cmd.Stderr = &out, &out
	err := cmd.Run()
	return strings.TrimSpace(out.String()), err
}

// Available: o git está instalado.
func Available() bool { _, err := exec.LookPath("git"); return err == nil }

// IsRepo: a pasta está dentro de um repositório git.
func IsRepo(dir string) bool {
	if !Available() {
		return false
	}
	out, err := run(dir, "rev-parse", "--is-inside-work-tree")
	return err == nil && out == "true"
}

// identity usa o nome/e-mail do usuário; sem configuração, assina como Fábrica.
func identity(dir string) []string {
	if out, err := run(dir, "config", "user.email"); err == nil && out != "" {
		return nil
	}
	return []string{"-c", "user.name=Fábrica", "-c", "user.email=fabrica@localhost"}
}

// Commit grava só os arquivos indicados (caminhos absolutos dentro de root)
// e devolve o hash curto. Arquivos fora do repositório são ignorados.
func Commit(root string, files []string, message string) (string, error) {
	var rels []string
	for _, f := range files {
		rel, err := filepath.Rel(root, f)
		if err != nil || strings.HasPrefix(rel, "..") || filepath.IsAbs(rel) {
			continue
		}
		rels = append(rels, filepath.ToSlash(rel))
	}
	if len(rels) == 0 {
		return "", errors.New("nenhum arquivo do repositório para gravar")
	}
	if out, err := run(root, append([]string{"add", "--"}, rels...)...); err != nil {
		return "", fmt.Errorf("git add: %s", out)
	}
	args := append(identity(root), "commit", "--no-verify", "-m", message, "--")
	if out, err := run(root, append(args, rels...)...); err != nil {
		return "", fmt.Errorf("git commit: %s", out)
	}
	return run(root, "rev-parse", "--short", "HEAD")
}

// Revert desfaz um commit criando outro (o histórico continua).
func Revert(root, hash string) error {
	args := append(identity(root), "revert", "--no-edit", hash)
	if out, err := run(root, args...); err != nil {
		_, _ = run(root, "revert", "--abort")
		return fmt.Errorf("git revert: %s", out)
	}
	return nil
}
