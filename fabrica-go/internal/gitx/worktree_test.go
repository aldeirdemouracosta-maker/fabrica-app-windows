package gitx

import (
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
)

func git(t *testing.T, dir string, args ...string) {
	t.Helper()
	cmd := exec.Command("git", append([]string{"-c", "user.name=T", "-c", "user.email=t@t"}, args...)...)
	cmd.Dir = dir
	if out, err := cmd.CombinedOutput(); err != nil {
		t.Fatalf("git %v: %s", args, out)
	}
}

func TestWorktreeCopiesCommittedAndUncommitted(t *testing.T) {
	if !Available() {
		t.Skip("git não instalado")
	}
	root := t.TempDir()
	os.WriteFile(filepath.Join(root, "a.txt"), []byte("commitado\n"), 0o644)
	git(t, root, "init", "-q")
	git(t, root, "add", "-A")
	git(t, root, "commit", "-q", "-m", "inicial")
	os.WriteFile(filepath.Join(root, "b.txt"), []byte("ainda não commitado\n"), 0o644)

	dir, cleanup, err := Worktree(root)
	if err != nil {
		t.Fatal(err)
	}
	defer cleanup()

	a, err := os.ReadFile(filepath.Join(dir, "a.txt"))
	if err != nil || string(a) != "commitado\n" {
		t.Fatalf("a.txt: %q %v", a, err)
	}
	b, err := os.ReadFile(filepath.Join(dir, "b.txt"))
	if err != nil || string(b) != "ainda não commitado\n" {
		t.Fatalf("b.txt (não commitado) deveria ter sido copiado: %q %v", b, err)
	}
	// mudar no worktree não pode mudar o projeto real
	os.WriteFile(filepath.Join(dir, "a.txt"), []byte("mudou só no worktree\n"), 0o644)
	a2, _ := os.ReadFile(filepath.Join(root, "a.txt"))
	if string(a2) != "commitado\n" {
		t.Fatal("o worktree vazou de volta para o projeto real")
	}

	cleanup()
	if _, err := os.Stat(dir); !os.IsNotExist(err) {
		t.Fatal("cleanup deveria remover o worktree")
	}
	out, _ := exec.Command("git", "worktree", "list").Output()
	if strings.Contains(string(out), dir) {
		t.Fatal("git ainda lista o worktree removido")
	}
}

func TestWorktreeRefusesNonRepo(t *testing.T) {
	if _, _, err := Worktree(t.TempDir()); err == nil {
		t.Fatal("deveria recusar pasta sem git")
	}
}
