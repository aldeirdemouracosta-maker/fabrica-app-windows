package skills

import (
	"archive/zip"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func write(t *testing.T, path, body string) {
	t.Helper()
	os.MkdirAll(filepath.Dir(path), 0o755)
	if err := os.WriteFile(path, []byte(body), 0o644); err != nil {
		t.Fatal(err)
	}
}

func TestParse(t *testing.T) {
	name, desc, body, err := Parse("---\nname: minha-skill\ndescription: >\n  Faz uma coisa\n  em duas linhas.\nlicense: MIT\n---\n# Título\npasso 1\n")
	if err != nil || name != "minha-skill" || desc != "Faz uma coisa em duas linhas." || !strings.HasPrefix(body, "# Título") {
		t.Fatalf("%q %q %q %v", name, desc, body, err)
	}
	if _, _, _, err := Parse("# sem cabeçalho"); err == nil {
		t.Fatal("deveria recusar SKILL.md sem cabeçalho")
	}
}

func TestAllPriorityAndDisabled(t *testing.T) {
	proj, data := t.TempDir(), t.TempDir()
	write(t, filepath.Join(proj, ".agents", "skills", "revisar-codigo", "SKILL.md"), "---\nname: revisar-codigo\ndescription: versão do projeto\n---\nprojeto")
	write(t, filepath.Join(data, "skills", "minha", "SKILL.md"), "---\nname: minha\ndescription: do usuário\n---\nusuário")
	all := All(proj, data, map[string]bool{"refatorar": true})
	got := map[string]Skill{}
	for _, s := range all {
		got[s.Name] = s
	}
	if got["revisar-codigo"].Source != "projeto" || got["revisar-codigo"].Body() != "projeto" {
		t.Fatalf("a do projeto deveria vencer a embutida: %+v", got["revisar-codigo"])
	}
	if got["minha"].Source != "usuário" || !got["minha"].Removable {
		t.Fatal("skill do usuário")
	}
	if got["escrever-testes"].Source != "embutida" || got["refatorar"].Enabled {
		t.Fatal("embutidas / desligada")
	}
	if cat := Catalog(all, 5000); strings.Contains(cat, "- refatorar:") || !strings.Contains(cat, "- minha: do usuário") {
		t.Fatalf("catálogo:\n%s", cat)
	}
}

func TestInstallFolderZipAndPlugin(t *testing.T) {
	data := t.TempDir()
	src := t.TempDir()
	write(t, filepath.Join(src, "skills", "a", "SKILL.md"), "---\nname: skill-a\ndescription: A\n---\nA")
	write(t, filepath.Join(src, "skills", "b", "SKILL.md"), "---\nname: skill-b\ndescription: B\n---\nB")
	write(t, filepath.Join(src, "skills", "b", "scripts", "x.py"), "print(1)")
	res, err := Install(src, data)
	if err != nil || len(res.Skills) != 2 {
		t.Fatalf("%+v %v", res, err)
	}
	if !strings.Contains(findSkill(t, data, "skill-b").Body(), "scripts/x.py") {
		t.Fatal("arquivos extras da skill não aparecem")
	}

	// .zip com um plugin (plugin.json + .mcp.json + skills/)
	zp := filepath.Join(t.TempDir(), "plug.zip")
	f, _ := os.Create(zp)
	w := zip.NewWriter(f)
	for name, body := range map[string]string{
		"meu-plugin/plugin.json":       `{"name":"meu-plugin","description":"teste"}`,
		"meu-plugin/.mcp.json":         `{"mcpServers":{"git":{"command":"uvx","args":["mcp-server-git"]}}}`,
		"meu-plugin/skills/c/SKILL.md": "---\nname: skill-c\ndescription: C\n---\nC",
	} {
		fw, _ := w.Create(name)
		fw.Write([]byte(body))
	}
	w.Close()
	f.Close()
	res, err = Install(zp, data)
	if err != nil || len(res.Plugins) != 1 {
		t.Fatalf("%+v %v", res, err)
	}
	pl := Plugins(data, nil)
	if len(pl) != 1 || pl[0].Skills != 1 || len(pl[0].MCP) != 1 || pl[0].MCP[0].Command != "uvx" {
		t.Fatalf("%+v", pl)
	}
	if s := findSkill(t, data, "skill-c"); s.Source != "plugin:meu-plugin" {
		t.Fatal(s.Source)
	}
	if err := Remove(data, "plugin:meu-plugin"); err != nil || len(Plugins(data, nil)) != 0 {
		t.Fatal("remover plugin")
	}
	if err := Remove(data, "revisar-codigo"); err == nil {
		t.Fatal("não pode apagar skill embutida")
	}
}

func findSkill(t *testing.T, data, name string) Skill {
	for _, s := range All("", data, nil) {
		if s.Name == name {
			return s
		}
	}
	t.Fatalf("skill %s não encontrada", name)
	return Skill{}
}

// Instala do GitHub de verdade (repositório oficial de skills). Só com rede.
func TestInstallFromGitHub(t *testing.T) {
	if os.Getenv("FABRICA_NET") != "1" {
		t.Skip("defina FABRICA_NET=1 para baixar do GitHub")
	}
	data := t.TempDir()
	res, err := Install("https://github.com/anthropics/skills", data)
	if err != nil || len(res.Skills) < 3 {
		t.Fatalf("%+v %v", res, err)
	}
	t.Logf("%d skills: %v", len(res.Skills), res.Skills)
}
