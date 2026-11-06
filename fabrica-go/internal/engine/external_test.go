package engine

import (
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"testing"

	"fabrica/internal/tasks"
)

// fakeAgent põe no PATH um "claude" de mentira que muda calc.go, apaga
// calc_extra.go e cria novo.go, respondendo no formato stream-json.
func fakeAgent(t *testing.T) {
	t.Helper()
	if runtime.GOOS == "windows" {
		t.Skip("script de shell")
	}
	bin := t.TempDir()
	script := `#!/bin/sh
printf '{"type":"system","subtype":"init"}\n'
printf '{"type":"assistant","message":{"content":[{"type":"text","text":"vou adicionar Sub"},{"type":"tool_use","name":"Edit","input":{"file_path":"calc.go"}}]}}\n'
printf '\nfunc Sub(a, b int) int { return a - b }\n' >> calc.go
rm -f calc_extra.go
printf 'package calc\n' > novo.go
printf '{"type":"result","subtype":"success","result":"Sub adicionada pelo Claude Code"}\n'
`
	os.WriteFile(filepath.Join(bin, "claude"), []byte(script), 0o755)
	t.Setenv("PATH", bin+string(os.PathListSeparator)+os.Getenv("PATH"))
}

func TestExternalAgentChangesGoThroughReviewAndUndo(t *testing.T) {
	fakeAgent(t)
	e, _, _, proj := setup(t, nil)
	os.WriteFile(filepath.Join(proj, "calc_extra.go"), []byte("package calc\n"), 0o644)
	cfg := e.Config()
	cfg.Engine = "claude"
	if err := e.SaveConfig(cfg); err != nil {
		t.Fatal(err)
	}
	found := false
	for _, a := range e.Agents() {
		found = found || (a.ID == "claude" && a.Found)
	}
	if !found {
		t.Fatal("não detectou o claude no PATH")
	}
	e.Send("adicione uma função Sub")
	tk := waitTask(t, e, func(t tasks.Task) bool { return t.Status == tasks.Applied || t.Status == tasks.Failed })
	if tk.Status != tasks.Applied || tk.Engine != "claude" || tk.Summary != "Sub adicionada pelo Claude Code" {
		t.Fatalf("status=%s engine=%s resumo=%q", tk.Status, tk.Engine, tk.Summary)
	}
	if tk.Gates != "verdes" || !strings.Contains(tk.Diff, "+func Sub") || len(tk.Files) != 3 {
		t.Fatalf("gates=%s arquivos=%v diff=%s", tk.Gates, tk.Files, tk.Diff)
	}
	if len(tk.Steps) == 0 || tk.Steps[0].Action != "Edit" || !strings.Contains(tk.Steps[0].Thought, "vou adicionar") {
		t.Fatalf("etapas: %+v", tk.Steps)
	}
	b, _ := os.ReadFile(filepath.Join(proj, "calc.go"))
	if !strings.Contains(string(b), "func Sub") {
		t.Fatal("mudança não aplicada")
	}
	if _, err := os.Stat(filepath.Join(proj, "calc_extra.go")); !os.IsNotExist(err) {
		t.Fatal("o arquivo apagado pelo agente deveria estar apagado depois de aplicar")
	}
	if _, err := e.Send("desfaz"); err != nil {
		t.Fatal(err)
	}
	b, _ = os.ReadFile(filepath.Join(proj, "calc.go"))
	if strings.Contains(string(b), "func Sub") {
		t.Fatal("desfazer não voltou calc.go")
	}
	if _, err := os.Stat(filepath.Join(proj, "calc_extra.go")); err != nil {
		t.Fatal("desfazer não trouxe de volta o arquivo apagado")
	}
	if _, err := os.Stat(filepath.Join(proj, "novo.go")); !os.IsNotExist(err) {
		t.Fatal("desfazer não apagou o arquivo novo")
	}
}

func TestExternalAgentInSuggestModeLeavesDiskUntouched(t *testing.T) {
	fakeAgent(t)
	e, _, _, proj := setup(t, nil)
	cfg := e.Config()
	cfg.Engine, cfg.Level = "claude", "sugerir"
	e.SaveConfig(cfg)
	before, _ := os.ReadFile(filepath.Join(proj, "calc.go"))
	e.Send("adicione uma função Sub")
	tk := waitTask(t, e, func(t tasks.Task) bool { return t.Status == tasks.Review || t.Status == tasks.Failed })
	if tk.Status != tasks.Review {
		t.Fatalf("status=%s %s", tk.Status, tk.Summary)
	}
	if after, _ := os.ReadFile(filepath.Join(proj, "calc.go")); string(after) != string(before) {
		t.Fatal("no modo Sugerir o disco não pode mudar antes de aprovar")
	}
	if err := e.ApplyTask(tk.ID); err != nil {
		t.Fatal(err)
	}
	if after, _ := os.ReadFile(filepath.Join(proj, "calc.go")); !strings.Contains(string(after), "func Sub") {
		t.Fatal("aplicar não gravou")
	}
}
