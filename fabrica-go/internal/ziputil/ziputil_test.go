package ziputil

import (
	"archive/zip"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func makeZip(t *testing.T, files map[string]string) string {
	p := filepath.Join(t.TempDir(), "tatu-escavador.zip")
	f, _ := os.Create(p)
	w := zip.NewWriter(f)
	for name, body := range files {
		fw, _ := w.Create(name)
		fw.Write([]byte(body))
	}
	w.Close()
	f.Close()
	return p
}

func TestExtractSingleTopFolder(t *testing.T) {
	z := makeZip(t, map[string]string{"tatu/jogo.py": "import pygame\n", "tatu/assets/x.txt": "x"})
	dest, err := Extract(z, t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	if filepath.Base(dest) != "tatu" {
		t.Fatalf("pasta do projeto: %s", dest)
	}
	if b, _ := os.ReadFile(filepath.Join(dest, "jogo.py")); string(b) != "import pygame\n" {
		t.Fatal("jogo.py não extraído na raiz do projeto")
	}
}

func TestExtractLooseFilesAndUniqueName(t *testing.T) {
	parent := t.TempDir()
	z := makeZip(t, map[string]string{"jogo.py": "a", "src/b.py": "b"})
	d1, err := Extract(z, parent)
	if err != nil {
		t.Fatal(err)
	}
	d2, _ := Extract(z, parent)
	if filepath.Base(d1) != "tatu-escavador" || filepath.Base(d2) != "tatu-escavador-2" {
		t.Fatalf("%s %s", d1, d2)
	}
}

func TestExtractRejectsZipSlip(t *testing.T) {
	parent := t.TempDir()
	for _, bad := range []string{"../fora.txt", "/etc/x", "a/../../fora.txt", `..\fora.txt`, "C:/Windows/x"} {
		z := makeZip(t, map[string]string{bad: "mal"})
		if _, err := Extract(z, parent); err == nil {
			t.Errorf("aceitou caminho perigoso %q", bad)
		}
	}
	if _, err := os.Stat(filepath.Join(filepath.Dir(parent), "fora.txt")); err == nil {
		t.Fatal("escreveu fora da pasta!")
	}
	entries, _ := os.ReadDir(parent)
	if len(entries) != 0 {
		t.Fatalf("sobrou pasta de extração recusada: %v", entries)
	}
}

func TestListAndRead(t *testing.T) {
	z := makeZip(t, map[string]string{"tatu/jogo.py": "print('oi')\n", "tatu/img.bin": "\x00\x01"})
	l, err := List(z)
	if err != nil || !strings.Contains(l, "tatu/jogo.py") || !strings.Contains(l, "2 arquivo(s)") {
		t.Fatalf("%v\n%s", err, l)
	}
	if s, err := Read(z, "tatu/jogo.py"); err != nil || s != "print('oi')\n" {
		t.Fatalf("%q %v", s, err)
	}
	if _, err := Read(z, "tatu/img.bin"); err == nil || !strings.Contains(err.Error(), "binário") {
		t.Fatal("binário deveria ser recusado")
	}
	zp, inner, ok := Split(`pasta\Tatu.ZIP!tatu\jogo.py`) // barras do Windows
	if !ok || zp != `pasta\Tatu.ZIP` || inner != "tatu/jogo.py" {
		t.Fatalf("%q %q %v", zp, inner, ok)
	}
	zp, inner, ok = Split("pasta/Tatu.ZIP!tatu/jogo.py")
	if !ok || !strings.HasSuffix(zp, "Tatu.ZIP") || inner != "tatu/jogo.py" {
		t.Fatalf("%q %q %v", zp, inner, ok)
	}
}
