package skills

import (
	"path/filepath"
	"strings"
	"testing"
)

func TestClaudeMarketplaceWithCommandsAndAgents(t *testing.T) {
	repo, data := t.TempDir(), t.TempDir()
	write(t, filepath.Join(repo, ".claude-plugin", "marketplace.json"),
		`{"name":"loja","plugins":[{"name":"revisao","description":"Revisão de PR","source":"./plugins/revisao"},
		{"name":"fora","source":{"source":"github","repo":"x/y"}}]}`)
	pl := filepath.Join(repo, "plugins", "revisao")
	write(t, filepath.Join(pl, "commands", "revisar-pr.md"), "---\ndescription: Revisa o PR\nargument-hint: [arquivo]\n---\nRevise $ARGUMENTS com cuidado. Primeiro: $1\n")
	write(t, filepath.Join(pl, "commands", "git", "resumo.md"), "Resuma as mudanças do git.\n")
	write(t, filepath.Join(pl, "agents", "code-reviewer.md"), "---\nname: code-reviewer\ndescription: Revisor exigente\n---\nSeja exigente.\n")
	write(t, filepath.Join(repo, "skills", "solta", "SKILL.md"), "---\nname: solta\ndescription: skill solta\n---\ncorpo\n")

	res, err := installFrom(repo, data)
	if err != nil {
		t.Fatal(err)
	}
	if strings.Join(res.Plugins, ",") != "revisao" || strings.Join(res.Skills, ",") != "solta" {
		t.Fatalf("instalado: %+v", res)
	}
	ps := Plugins(data, nil)
	if len(ps) != 1 || ps[0].Commands != 2 || ps[0].Agents != 1 {
		t.Fatalf("plugins: %+v", ps)
	}
	cmds := Commands("", data, nil)
	c, ok := FindCommand(cmds, "revisar-pr")
	if !ok || c.Hint != "[arquivo]" || c.Source != "plugin:revisao" {
		t.Fatalf("comandos: %+v", cmds)
	}
	if got := c.Expand("main.go util.go"); got != "Revise main.go util.go com cuidado. Primeiro: main.go" {
		t.Fatalf("expand: %q", got)
	}
	if g, ok := FindCommand(cmds, "git:resumo"); !ok || !strings.Contains(g.Expand("só hoje"), "PEDIDO: só hoje") {
		t.Fatal("comando em subpasta ou sem $ARGUMENTS")
	}
	as := Assistants("", data, nil)
	if as[0].ID != Default {
		t.Fatalf("o padrão vem primeiro: %+v", as[0])
	}
	a := FindAssistant(as, "code-reviewer")
	if a.Source != "plugin:revisao" || a.Name != "Code reviewer" || !strings.Contains(a.Instructions(), "Seja exigente") {
		t.Fatalf("assistente do plugin: %+v", a)
	}
	// plugin desligado some com os comandos e assistentes dele
	off := map[string]bool{"plugin:revisao": true}
	if len(Commands("", data, off)) != 0 || FindAssistant(Assistants("", data, off), "code-reviewer").ID != Default {
		t.Fatal("plugin desligado ainda aparece")
	}
}

func TestProjectAssistantOverridesBuiltin(t *testing.T) {
	proj := t.TempDir()
	write(t, filepath.Join(proj, ".claude", "agents", "revisor.md"), "---\nname: revisor\ndescription: do projeto\nicon: 🧐\n---\nregras do projeto\n")
	a := FindAssistant(Assistants(proj, t.TempDir(), nil), "revisor")
	if a.Source != "projeto" || a.Icon != "🧐" {
		t.Fatalf("%+v", a)
	}
	if FindAssistant(nil, "nao-existe").ID != Default {
		t.Fatal("sem lista deveria cair no padrão")
	}
}
