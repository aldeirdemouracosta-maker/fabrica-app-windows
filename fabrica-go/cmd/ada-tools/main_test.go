package main

import (
	"archive/zip"
	"os"
	"path/filepath"
	"testing"
)

func TestInvalid(t *testing.T) {
	if run([]string{"shell", "not-allowed"}) == nil {
		t.Fatal("unexpected command")
	}
}
func TestImport(t *testing.T) {
	for _, name := range []string{"src/main.rs", "../escape"} {
		root := t.TempDir()
		path := filepath.Join(root, "project.zip")
		f, err := os.Create(path)
		if err != nil {
			t.Fatal(err)
		}
		z := zip.NewWriter(f)
		w, err := z.Create(name)
		if err != nil {
			t.Fatal(err)
		}
		w.Write([]byte("sample"))
		z.Close()
		f.Close()
		if err := run([]string{"zip", path, root}); (err != nil) != (name == "../escape") {
			t.Fatal(name, err)
		}
	}
}
func TestNoGates(t *testing.T) {
	if err := run([]string{"test", t.TempDir()}); err != nil {
		t.Fatal(err)
	}
}
