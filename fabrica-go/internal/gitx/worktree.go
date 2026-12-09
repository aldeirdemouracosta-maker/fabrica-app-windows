package gitx

import (
	"fmt"
	"io"
	"os"
	"path/filepath"

	"fabrica/internal/workspace"
)

// Worktree cria uma cópia isolada do projeto num "git worktree" (sem duplicar
// o histórico, só os arquivos), para uma tarefa trabalhar sem interferir nas
// outras que estejam rodando ao mesmo tempo. Como o worktree por si só reflete
// só o que está commitado, as mudanças que ainda não foram commitadas na pasta
// real são copiadas por cima, para a cópia começar igual ao que está na tela.
//
// cleanup() remove o worktree; chame sempre, mesmo em erro.
func Worktree(root string) (dir string, cleanup func(), err error) {
	if !IsRepo(root) {
		return "", func() {}, fmt.Errorf("%s não é um repositório git", root)
	}
	dir, err = os.MkdirTemp("", "fabrica-worktree-")
	if err != nil {
		return "", func() {}, err
	}
	noop := func() {}
	// --detach: não cria/mexe em branch nenhuma; HEAD: o commit atual.
	if out, err := run(root, "worktree", "add", "--detach", "--quiet", dir, "HEAD"); err != nil {
		os.RemoveAll(dir)
		return "", noop, fmt.Errorf("git worktree add: %s", out)
	}
	cleanup = func() {
		_, _ = run(root, "worktree", "remove", "--force", dir)
		os.RemoveAll(dir) // caso o remove acima falhe, garante que não sobra lixo
	}
	if err := copyUncommitted(root, dir); err != nil {
		cleanup()
		return "", noop, fmt.Errorf("copiar mudanças ainda não commitadas: %w", err)
	}
	return dir, cleanup, nil
}

// copyUncommitted copia por cima do worktree (limpo, só com o commitado) os
// arquivos da pasta real — assim as mudanças ainda não commitadas (ou ainda
// nem salvas no git) também aparecem para a tarefa trabalhar em cima delas.
func copyUncommitted(src, dst string) error {
	return filepath.WalkDir(src, func(p string, d os.DirEntry, err error) error {
		if err != nil {
			return nil
		}
		rel, _ := filepath.Rel(src, p)
		if rel == "." {
			return nil
		}
		if d.IsDir() {
			if workspace.SkipDirs[d.Name()] || d.Name() == ".git" {
				return filepath.SkipDir
			}
			return os.MkdirAll(filepath.Join(dst, rel), 0o755)
		}
		if !d.Type().IsRegular() {
			return nil
		}
		in, err := os.Open(p)
		if err != nil {
			return nil
		}
		defer in.Close()
		target := filepath.Join(dst, rel)
		if err := os.MkdirAll(filepath.Dir(target), 0o755); err != nil {
			return err
		}
		out, err := os.Create(target)
		if err != nil {
			return err
		}
		_, err = io.Copy(out, in)
		out.Close()
		return err
	})
}
