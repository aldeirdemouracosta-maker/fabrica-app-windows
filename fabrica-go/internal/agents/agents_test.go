package agents

import (
	"errors"
	"os"
	"path/filepath"
	"runtime"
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
	// atalho em formato não reconhecido: em vez de abortar, roda o .cmd direto
	// (plano B), achatando quebras de linha nos argumentos.
	os.WriteFile(shim, []byte("@echo off\r\nalgo-estranho %*\r\n"), 0o644)
	cmd, err = command(t.Context(), shim, []string{"linha1\nlinha2"})
	if err != nil {
		t.Fatal(err)
	}
	if cmd.Path != shim || cmd.Args[1] != "linha1 linha2" {
		t.Fatalf("plano B: path=%q args=%q", cmd.Path, cmd.Args)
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

	// formato real do @qwen-code/qwen-code (cli-entry.js), para travar o caso que
	// o usuário relatou
	qdir := t.TempDir()
	qscript := filepath.Join(qdir, "node_modules", "@qwen-code", "qwen-code", "cli-entry.js")
	os.MkdirAll(filepath.Dir(qscript), 0o755)
	os.WriteFile(qscript, []byte("//"), 0o644)
	os.WriteFile(filepath.Join(qdir, "node.exe"), []byte(""), 0o755)
	qshim := filepath.Join(qdir, "qwen.cmd")
	os.WriteFile(qshim, []byte("@ECHO off\r\nGOTO start\r\n:find_dp0\r\nSET dp0=%~dp0\r\nEXIT /b\r\n:start\r\n"+
		`endLocal & goto #_undefined_# 2>NUL || title %COMSPEC% & set PATHEXT=%PATHEXT:;.JS;=;% & "%_prog%"  "%dp0%\node_modules\@qwen-code\qwen-code\cli-entry.js" %*`+"\r\n"), 0o644)
	cmd, err = command(t.Context(), qshim, []string{"exec"})
	if err != nil {
		t.Fatal(err)
	}
	if cmd.Args[1] != qscript {
		t.Fatalf("qwen: script=%q, esperado %q", cmd.Args[1], qscript)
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

func TestRunSubstitutesVarsAndPassesEnv(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("script de shell")
	}
	dir := t.TempDir()
	rec := filepath.Join(dir, "rec.txt")
	script := filepath.Join(dir, "ag.sh")
	os.WriteFile(script, []byte("#!/bin/sh\nfor a in \"$@\"; do echo \"A=$a\" >> \""+rec+"\"; done\necho \"E=$MEU_AMBIENTE\" >> \""+rec+"\"\necho feito\n"), 0o755)
	a := Agent{ID: "x", Name: "X", Path: script, Found: true,
		Args: []string{"--url", "{base_url}", "-m", "{model}", "-t", "{prompt}"},
		Vars: map[string]string{"base_url": "http://h/v1", "model": "openai/m"},
		Env:  []string{"MEU_AMBIENTE=ola"}}
	// um pedido que contém "{model}" não pode ser reescrito pelas Vars
	if _, err := Run(t.Context(), a, dir, "use {model} aqui", nil); err != nil {
		t.Fatal(err)
	}
	b, _ := os.ReadFile(rec)
	for _, want := range []string{"A=http://h/v1", "A=openai/m", "A=use {model} aqui", "E=ola"} {
		if !strings.Contains(string(b), want) {
			t.Fatalf("faltou %q:\n%s", want, b)
		}
	}
}

func TestMiniSWEAgentIsKnown(t *testing.T) {
	var found bool
	for _, a := range Known {
		if a.ID == "miniswe" {
			found = true
			if a.Bin != "mini" || len(a.Env) == 0 || !strings.Contains(strings.Join(a.Args, " "), "{model}") {
				t.Fatalf("definição incompleta: %+v", a)
			}
		}
	}
	if !found {
		t.Fatal("mini-SWE-agent não está em Known")
	}
}
