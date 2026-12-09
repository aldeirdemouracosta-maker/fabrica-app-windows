package uitest

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func project(t *testing.T, files map[string]string) string {
	dir := t.TempDir()
	for name, body := range files {
		p := filepath.Join(dir, name)
		os.MkdirAll(filepath.Dir(p), 0o755)
		os.WriteFile(p, []byte(body), 0o644)
	}
	return dir
}

func TestDetect(t *testing.T) {
	cases := []struct {
		files map[string]string
		kind  string
	}{
		{map[string]string{"jogo.py": "import pygame\n"}, "pygame"},
		{map[string]string{"app/main.py": "from PySide6.QtWidgets import QApplication\n"}, "qt"},
		{map[string]string{"app.py": "import tkinter as tk\n"}, "tkinter"},
		{map[string]string{"package.json": `{"dependencies":{"react":"18"}}`}, "web"},
		{map[string]string{"index.html": "<button>Oi</button>"}, "web"},
		{map[string]string{"MeuApp.csproj": "<Project/>"}, "windows"},
		// o teste gerado (pasta tests) não muda a detecção
		{map[string]string{"jogo.py": "import pygame\n", "tests/test_tela.py": "from PySide6 import QtCore\n"}, "pygame"},
	}
	for _, c := range cases {
		r, ok := Detect(project(t, c.files))
		if !ok || r.Kind != c.kind {
			t.Errorf("%v: %q ok=%v, quero %q", c.files, r.Kind, ok, c.kind)
		}
	}
	if _, ok := Detect(project(t, map[string]string{"calc.py": "def soma(a, b): return a + b\n"})); ok {
		t.Error("projeto sem interface não deveria ter receita")
	}
}

func TestGoalHasModelAndInstall(t *testing.T) {
	r, _ := Detect(project(t, map[string]string{"jogo.py": "import pygame\n"}))
	g := r.Goal("teste as teclas do jogo")
	for _, want := range []string{"SDL_VIDEODRIVER", "pygame.event.post", "pip install pytest pygame", "teste as teclas do jogo", "tests/test_tela.py"} {
		if !strings.Contains(g, want) {
			t.Errorf("objetivo sem %q", want)
		}
	}
}
