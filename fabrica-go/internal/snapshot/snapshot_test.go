package snapshot

import (
	"os"
	"path/filepath"
	"testing"
)

func TestChangesAndRestore(t *testing.T) {
	root := t.TempDir()
	write := func(rel, s string) {
		p := filepath.Join(root, rel)
		os.MkdirAll(filepath.Dir(p), 0o755)
		os.WriteFile(p, []byte(s), 0o644)
	}
	write("a.py", "a = 1\n")
	write("b.py", "b = 2\n")
	write("node_modules/x.js", "ignorado")
	s, err := Take(root)
	if err != nil {
		t.Fatal(err)
	}
	write("a.py", "a = 10\n")              // alterado
	os.Remove(filepath.Join(root, "b.py")) // apagado
	write("novo/c.py", "c = 3\n")          // novo, numa pasta nova
	write("node_modules/x.js", "mudou mas é ignorado")
	ch := s.Changes()
	if len(ch) != 3 || ch[0].Rel != "a.py" || ch[1].Rel != "b.py" || !ch[1].Deleted || ch[2].Rel != "novo/c.py" || !ch[2].New {
		t.Fatalf("mudanças erradas: %+v", ch)
	}
	if err := s.Restore(ch); err != nil {
		t.Fatal(err)
	}
	if b, _ := os.ReadFile(filepath.Join(root, "a.py")); string(b) != "a = 1\n" {
		t.Fatalf("a.py não voltou: %q", b)
	}
	if b, _ := os.ReadFile(filepath.Join(root, "b.py")); string(b) != "b = 2\n" {
		t.Fatal("b.py não voltou")
	}
	if _, err := os.Stat(filepath.Join(root, "novo")); !os.IsNotExist(err) {
		t.Fatal("a pasta nova vazia deveria sumir")
	}
	if len(s.Changes()) != 0 {
		t.Fatal("depois de restaurar não deveria haver mudanças")
	}
}
