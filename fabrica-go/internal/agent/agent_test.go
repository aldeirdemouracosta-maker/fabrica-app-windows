package agent

import (
	"context"
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"fabrica/internal/ai"
	"fabrica/internal/workspace"
)

func TestUnifiedDiff(t *testing.T) {
	d := UnifiedDiff("a.py", "x = 1\ny = 2\nz = 3\n", "x = 1\ny = 20\nz = 3\nw = 4\n")
	for _, want := range []string{"--- a/a.py", "-y = 2", "+y = 20", "+w = 4", " x = 1"} {
		if !strings.Contains(d, want) {
			t.Fatalf("faltou %q em:\n%s", want, d)
		}
	}
	if UnifiedDiff("a", "igual\n", "igual\n") != "" {
		t.Fatal("diff de arquivos iguais deveria ser vazio")
	}
}

func TestParseActionTolerant(t *testing.T) {
	for _, raw := range []string{
		`{"thought":"ok","action":"finish","summary":"pronto"}`,
		"```json\n{\"thought\":\"ok\",\"action\":\"finish\"}\n```",
		"<think>hmm</think> {\"thought\":\"ok\",\"action\":\"finish\"}",
		"Claro! {\"thought\":\"ok\",\"action\":\"finish\"}",
	} {
		if a, err := parseAction(raw); err != nil || a.Action != "finish" {
			t.Errorf("%q: %v", raw, err)
		}
	}
	if _, err := parseAction(`{"thought":"x","action":"apagar_tudo"}`); err == nil {
		t.Error("ação desconhecida deveria falhar")
	}
}

func TestLooseEditAndReadBeforeEdit(t *testing.T) {
	dir := t.TempDir()
	os.WriteFile(filepath.Join(dir, "m.py"), []byte("def f():\n    return 1   \n"), 0o644)
	ws, _ := workspace.New(dir, nil, nil, nil)
	s := &Session{Overlay: NewOverlay(ws)}
	abs := filepath.Join(dir, "m.py")
	if obs, ok := s.edit(abs, Action{Path: "m.py", Old: "return 1", New: "return 2"}); ok {
		t.Fatalf("editou sem ler: %s", obs)
	}
	s.Overlay.Read(abs)
	if obs, ok := s.edit(abs, Action{Path: "m.py", Old: "def f():\n  return 1", New: "def f():\n    return 2"}); !ok {
		t.Fatalf("edição tolerante falhou: %s", obs)
	}
	if !strings.Contains(s.Overlay.Diff(), "+    return 2") {
		t.Fatal(s.Overlay.Diff())
	}
	if b, _ := os.ReadFile(abs); strings.Contains(string(b), "return 2") {
		t.Fatal("o disco não pode mudar antes de aplicar")
	}
}

func TestMCPToolsOnlyWhenRelevant(t *testing.T) {
	s := &Session{}
	if s.mcpTools("adicione um placar") != nil {
		t.Fatal("sem MCP deve ser nil")
	}
	for _, g := range []string{"decompile a função main", "abra o binário no Ghidra"} {
		found := false
		for _, w := range reWords {
			if strings.Contains(strings.ToLower(g), w) {
				found = true
			}
		}
		if !found {
			t.Errorf("%q deveria ativar as ferramentas do Ghidra", g)
		}
	}
}

func TestReadOnlyCommands(t *testing.T) {
	for cmd, want := range map[string]bool{
		"git status": true, "git diff --stat": true, "go version": true,
		"pip install x": false, "git status; rm -rf /": false, "ls > x": false, "rm -rf build": false,
	} {
		if isReadOnly(cmd) != want {
			t.Errorf("%q: %v", cmd, !want)
		}
	}
}

func TestPartialThought(t *testing.T) {
	th, act := partial(`{"thought": "vou ler o \"jogo.py\" para ent`)
	if th != `vou ler o "jogo.py" para ent` || act != "" {
		t.Fatalf("%q %q", th, act)
	}
	_, act = partial(`{"thought":"x","action":"read_file","pa`)
	if act != "read_file" {
		t.Fatal(act)
	}
}

func TestNativeToolCallingWritesAndFinishes(t *testing.T) {
	dir := t.TempDir()
	os.WriteFile(filepath.Join(dir, "m.py"), []byte("x = 1\n"), 0o644)
	ws, _ := workspace.New(dir, nil, nil, nil)
	calls := 0
	s := &Session{
		Overlay: NewOverlay(ws),
		ChatTools: func(ctx context.Context, msgs []ai.Message, tools []ai.Tool) (ai.ToolCall, bool, string, error) {
			calls++
			if len(tools) != len(Actions) {
				t.Fatalf("esperava %d ferramentas, veio %d", len(Actions), len(tools))
			}
			switch calls {
			case 1:
				return ai.ToolCall{Name: "read_file", Args: json.RawMessage(`{"thought":"lê","path":"m.py"}`)}, true, "", nil
			case 2:
				return ai.ToolCall{Name: "write_file", Args: json.RawMessage(`{"thought":"grava","path":"m.py","content":"x = 2\n"}`)}, true, "", nil
			default:
				return ai.ToolCall{Name: "finish", Args: json.RawMessage(`{"thought":"pronto","summary":"feito"}`)}, true, "", nil
			}
		},
		Chat: func(context.Context, []ai.Message, map[string]any, func(string)) (string, error) {
			t.Fatal("não deveria cair para o JSON schema quando o tool calling funciona")
			return "", nil
		},
	}
	res := s.Run(context.Background(), "mude o x")
	if res.Status != "finished" || res.Summary != "feito" {
		t.Fatalf("res=%+v", res)
	}
	if len(res.Changes) != 1 || res.Changes[0].Content != "x = 2\n" {
		t.Fatalf("mudanças=%+v", res.Changes)
	}
	if calls != 3 {
		t.Fatalf("esperava 3 chamadas, veio %d", calls)
	}
}

func TestNativeToolCallingFallsBackToSchemaOnce(t *testing.T) {
	dir := t.TempDir()
	ws, _ := workspace.New(dir, nil, nil, nil)
	toolCalls, chatCalls := 0, 0
	s := &Session{
		Overlay: NewOverlay(ws),
		ChatTools: func(context.Context, []ai.Message, []ai.Tool) (ai.ToolCall, bool, string, error) {
			toolCalls++
			return ai.ToolCall{}, false, "não sei chamar ferramentas", nil
		},
		Chat: func(ctx context.Context, msgs []ai.Message, schema map[string]any, onToken func(string)) (string, error) {
			chatCalls++
			if schema == nil {
				t.Fatal("o caminho de fallback deveria pedir o JSON schema")
			}
			return `{"thought":"ok","action":"finish","summary":"via schema"}`, nil
		},
	}
	res := s.Run(context.Background(), "faça algo")
	if res.Status != "finished" || res.Summary != "via schema" {
		t.Fatalf("res=%+v", res)
	}
	if toolCalls != 1 {
		t.Fatalf("deveria tentar ChatTools só uma vez por sessão, tentou %d", toolCalls)
	}
	if chatCalls != 1 {
		t.Fatalf("esperava 1 chamada ao Chat (schema), veio %d", chatCalls)
	}
}

func TestActionToolsCoverAllActions(t *testing.T) {
	tools := actionTools()
	if len(tools) != len(Actions) {
		t.Fatalf("esperava %d, veio %d", len(Actions), len(tools))
	}
	for _, name := range Actions {
		found := false
		for _, tl := range tools {
			if tl.Name == name {
				found = true
				if tl.Description == "" {
					t.Errorf("%s sem descrição", name)
				}
			}
		}
		if !found {
			t.Errorf("faltou a ferramenta %s", name)
		}
	}
}
