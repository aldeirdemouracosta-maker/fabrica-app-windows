package engine

import (
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"testing"

	"fabrica/internal/config"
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

// fakeMini põe no PATH um "mini" de mentira (mini-SWE-agent) que corrige calc.go
// e grava, fora do projeto, os argumentos e as variáveis que recebeu.
func fakeMini(t *testing.T) (rec string) {
	t.Helper()
	if runtime.GOOS == "windows" {
		t.Skip("script de shell")
	}
	bin := t.TempDir()
	rec = filepath.Join(t.TempDir(), "recebido.txt")
	script := `#!/bin/sh
for a in "$@"; do printf 'ARG=%s\n' "$a" >> "$FAKE_REC"; done
printf 'ENV_CONFIGURED=%s\nENV_KEY=%s\nENV_NOPROXY=%s\n' "$MSWEA_CONFIGURED" "$OPENAI_API_KEY" "$NO_PROXY" >> "$FAKE_REC"
printf '\nfunc Sub(a, b int) int { return a - b }\n' >> calc.go
echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT
`
	os.WriteFile(filepath.Join(bin, "mini"), []byte(script), 0o755)
	t.Setenv("PATH", bin+string(os.PathListSeparator)+os.Getenv("PATH"))
	t.Setenv("FAKE_REC", rec)
	return rec
}

func TestMiniSWEAgentUsesSettingsModel(t *testing.T) {
	rec := fakeMini(t)
	e, _, _, proj := setup(t, nil)
	cfg := e.Config()
	cfg.Engine, cfg.Model, cfg.BaseURL = "miniswe", "qwen3-coder", "http://127.0.0.1:9/v1"
	if err := e.SaveConfig(cfg); err != nil {
		t.Fatal(err)
	}
	e.Send("adicione uma função Sub")
	tk := waitTask(t, e, func(t tasks.Task) bool { return t.Status == tasks.Applied || t.Status == tasks.Failed })
	if tk.Status != tasks.Applied || tk.Engine != "miniswe" || !strings.Contains(tk.Diff, "+func Sub") {
		t.Fatalf("status=%s engine=%s resumo=%q diff=%s", tk.Status, tk.Engine, tk.Summary, tk.Diff)
	}
	b, _ := os.ReadFile(filepath.Join(proj, "calc.go"))
	if !strings.Contains(string(b), "func Sub") {
		t.Fatal("mudança do mini-SWE-agent não foi aplicada")
	}
	got, _ := os.ReadFile(rec)
	for _, want := range []string{
		"ARG=model.model_kwargs.api_base=http://127.0.0.1:9/v1", // endereço dos Ajustes
		"ARG=openai/qwen3-coder",                                // modelo dos Ajustes (prefixo do litellm)
		"ARG=litellm_textbased",                                 // ações em texto: melhor p/ modelo pequeno
		"ARG=--exit-immediately",
		"ENV_CONFIGURED=true", // pula o assistente interativo do 1º uso
		"ENV_KEY=local",       // servidor local sem chave
		"127.0.0.1",           // NO_PROXY inclui o servidor local
	} {
		if !strings.Contains(string(got), want) {
			t.Fatalf("faltou %q no que o mini recebeu:\n%s", want, got)
		}
	}
	if !strings.Contains(string(got), "adicione uma função Sub") {
		t.Fatalf("o pedido não chegou ao mini:\n%s", got)
	}
}

func TestMiniSWEAgentFailsClearlyWhenModelServerIsDown(t *testing.T) {
	fakeMini(t)
	e, _, _, _ := setup(t, nil)
	cfg := e.Config()
	cfg.Engine, cfg.Model, cfg.BaseURL = "miniswe", "auto", "http://127.0.0.1:1/v1"
	if err := e.SaveConfig(cfg); err != nil {
		t.Fatal(err)
	}
	e.Send("corrija o bug")
	tk := waitTask(t, e, func(t tasks.Task) bool { return t.Status == tasks.Applied || t.Status == tasks.Failed })
	if tk.Status != tasks.Failed || !strings.Contains(tk.Summary, "descobrir o modelo") {
		t.Fatalf("esperava falha clara; status=%s resumo=%q", tk.Status, tk.Summary)
	}
}

// O robô visual (Midscene) recebe o modelo de visão dos Ajustes como variáveis.
func TestVisualRobotGetsVisionEnv(t *testing.T) {
	e, _, _, _ := setup(t, nil)
	cfg := e.Config()
	cfg.Vision.BaseURL, cfg.Vision.Model = "http://127.0.0.1:8000/v1", "Qwen3-VL-8B"
	found := false
	for _, s := range e.mcpServers(cfg) {
		if s.Name == "Midscene" {
			found = true
			if s.Env["MIDSCENE_MODEL_NAME"] != "Qwen3-VL-8B" || s.Env["MIDSCENE_MODEL_BASE_URL"] != "http://127.0.0.1:8000/v1" || s.Env["MIDSCENE_MODEL_FAMILY"] != "qwen3-vl" {
				t.Fatalf("env: %v", s.Env)
			}
			if s.Enabled {
				t.Fatal("o robô visual deve vir desligado")
			}
		}
	}
	if !found {
		t.Fatal("o robô visual não foi registrado")
	}
}

// A auditoria de segurança (Strix) vem desligada e só enxerga as pastas do Fábrica.
func TestStrixAuditGetsModelAndOnlyFabricaFolders(t *testing.T) {
	e, _, _, _ := setup(t, nil)
	cfg := e.Config()
	cfg.Strix = config.Strix{LLM: "openai/gpt-5", APIKey: "k", MaxBudget: 7}
	cfg.AllowedDirs = append(cfg.AllowedDirs, "/outra/pasta")
	found := false
	for _, s := range e.mcpServers(cfg) {
		if s.Name != "Strix" {
			continue
		}
		found = true
		if s.Enabled {
			t.Fatal("a auditoria de segurança deve vir desligada")
		}
		if s.Env["STRIX_LLM"] != "openai/gpt-5" || s.Env["LLM_API_KEY"] != "k" || s.Env["FABRICA_STRIX_MAX_BUDGET"] != "7" {
			t.Fatalf("env: %v", s.Env)
		}
		roots := s.Env["FABRICA_STRIX_ROOTS"]
		if !strings.Contains(roots, "/outra/pasta") || !strings.Contains(roots, e.Project()) {
			t.Fatalf("pastas liberadas: %q", roots)
		}
	}
	if !found {
		t.Fatal("a auditoria de segurança não foi registrada")
	}
}
