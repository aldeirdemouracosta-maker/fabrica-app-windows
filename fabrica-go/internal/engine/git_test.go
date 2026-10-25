package engine

import (
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"

	"fabrica/internal/gitx"
	"fabrica/internal/tasks"
)

func git(t *testing.T, dir string, args ...string) string {
	t.Helper()
	cmd := exec.Command("git", append([]string{"-c", "user.name=T", "-c", "user.email=t@t"}, args...)...)
	cmd.Dir = dir
	out, err := cmd.CombinedOutput()
	if err != nil {
		t.Fatalf("git %v: %s", args, out)
	}
	return strings.TrimSpace(string(out))
}

func TestAutoCommitAndRevert(t *testing.T) {
	if !gitx.Available() {
		t.Skip("git não instalado")
	}
	e, _, _, proj := setup(t, addSub)
	git(t, proj, "init", "-q")
	git(t, proj, "add", "-A")
	git(t, proj, "commit", "-q", "-m", "inicial")
	os.WriteFile(filepath.Join(proj, "rascunho.txt"), []byte("não é da tarefa\n"), 0o644) // não pode entrar no commit

	e.Send("adicione uma função Sub em calc.go")
	tk := waitTask(t, e, func(t tasks.Task) bool { return t.Status == tasks.Applied })
	if tk.Commit == "" {
		t.Fatal("sem commit automático")
	}
	if log := git(t, proj, "log", "-1", "--format=%s"); !strings.HasPrefix(log, "fabrica: adicione uma função Sub") {
		t.Fatalf("mensagem do commit: %q", log)
	}
	if files := git(t, proj, "show", "--name-only", "--format=", "HEAD"); files != "calc.go" {
		t.Fatalf("commit levou arquivos demais: %q", files)
	}
	if st := git(t, proj, "status", "--porcelain"); !strings.Contains(st, "rascunho.txt") {
		t.Fatal("arquivo fora da tarefa deveria continuar sem commit")
	}

	if err := e.UndoTask(tk.ID); err != nil {
		t.Fatal(err)
	}
	if b, _ := os.ReadFile(filepath.Join(proj, "calc.go")); strings.Contains(string(b), "func Sub") {
		t.Fatal("desfazer não voltou o arquivo")
	}
	if log := git(t, proj, "log", "-1", "--format=%s"); !strings.HasPrefix(log, "Revert") {
		t.Fatalf("desfazer deveria criar um commit de reversão, último: %q", log)
	}
}

func TestNoCommitOutsideGit(t *testing.T) {
	e, _, _, _ := setup(t, addSub)
	e.Send("adicione uma função Sub em calc.go")
	tk := waitTask(t, e, func(t tasks.Task) bool { return t.Status == tasks.Applied })
	if tk.Commit != "" {
		t.Fatal("commit num projeto sem git")
	}
}
