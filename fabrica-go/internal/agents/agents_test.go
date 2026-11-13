package agents

import (
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestResolveNpmShimWithoutCmdExe(t *testing.T) {
	dir := t.TempDir()
	script := filepath.Join(dir, "node_modules", "@openai", "codex", "bin", "codex.js")
	os.MkdirAll(filepath.Dir(script), 0o755)
	os.WriteFile(script, []byte("//"), 0o644)
	node := filepath.Join(dir, "node.exe")
	os.WriteFile(node, []byte(""), 0o755)
	shim := filepath.Join(dir, "codex.cmd")
	os.WriteFile(shim, []byte("@ECHO off\r\nGOTO start\r\n:start\r\nSETLOCAL\r\n"+
		`"%_prog%"  "%dp0%\node_modules\@openai\codex\bin\codex.js" %*`+"\r\n"), 0o644)
	cmd, err := command(t.Context(), shim, []string{"exec", "corrija & del *"})
	if err != nil {
		t.Fatal(err)
	}
	if cmd.Path != node || len(cmd.Args) != 4 || cmd.Args[1] != script || cmd.Args[3] != "corrija & del *" {
		t.Fatalf("comando: %s %q", cmd.Path, cmd.Args)
	}
	for _, a := range cmd.Args {
		if strings.Contains(strings.ToLower(a), "cmd.exe") {
			t.Fatal("não pode passar pelo cmd.exe")
		}
	}
	os.WriteFile(shim, []byte("@echo off\r\nalgo-estranho %*\r\n"), 0o644)
	if _, err := command(t.Context(), shim, nil); err == nil {
		t.Fatal("atalho desconhecido deveria ser recusado")
	}

	// variante com separador "/" e sem o "%" final do dp0 (pnpm e geradores novos)
	os.WriteFile(shim, []byte("@IF EXIST \"%~dp0\\node.exe\" (\r\n"+
		`  "%~dp0\node.exe"  "%~dp0/node_modules/@openai/codex/bin/codex.js" %*`+"\r\n)\r\n"), 0o644)
	cmd, err = command(t.Context(), shim, []string{"exec"})
	if err != nil {
		t.Fatal(err)
	}
	if cmd.Args[1] != script {
		t.Fatalf("variante com /: script=%q, esperado %q", cmd.Args[1], script)
	}
}

func TestClaudeStreamJSON(t *testing.T) {
	out := strings.Join([]string{
		`{"type":"system","subtype":"init"}`,
		`{"type":"assistant","message":{"content":[{"type":"text","text":"Vou ler"},{"type":"tool_use","name":"Read","input":{"file_path":"a.py"}}]}}`,
		`{"type":"user","message":{"content":[{"type":"tool_result","content":"..."}]}}`,
		`{"type":"result","subtype":"success","result":"Pronto: a.py corrigido"}`,
	}, "\n")
	var evs []Event
	got := read(strings.NewReader(out), "claude-json", func(e Event) { evs = append(evs, e) })
	if got != "Pronto: a.py corrigido" || len(evs) != 2 || evs[1].Kind != "tool" || evs[1].Target != "a.py" {
		t.Fatalf("resumo=%q eventos=%+v", got, evs)
	}
}

func TestDetectAndNotInstalled(t *testing.T) {
	old := lookPath
	defer func() { lookPath = old }()
	lookPath = func(bin string) (string, error) {
		if bin == "codex" {
			return "/usr/bin/codex", nil
		}
		return "", errors.New("não achou")
	}
	if a, ok := Find("codex"); !ok || a.Path != "/usr/bin/codex" {
		t.Fatal("codex deveria ser achado")
	}
	if _, ok := Find("claude"); ok {
		t.Fatal("claude não está instalado")
	}
	if _, err := Run(t.Context(), Known[0], t.TempDir(), "x", nil); err == nil {
		t.Fatal("rodar um agente não instalado deveria dar erro")
	}
}
