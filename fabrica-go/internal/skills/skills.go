// Package skills carrega skills no padrão aberto SKILL.md (o mesmo do Claude
// Code, Codex, OpenHands e AionUi) e plugins (pacotes de skills + servidores MCP).
//
// Uma skill é uma pasta com SKILL.md: um cabeçalho com name e description e,
// depois, as instruções. O agente vê só o catálogo (nome + descrição) e lê as
// instruções com use_skill quando precisa — economiza contexto em modelos pequenos.
package skills

import (
	"embed"
	"encoding/json"
	"errors"
	"fmt"
	"io/fs"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strings"

	"fabrica/internal/config"
)

//go:embed builtin
var builtin embed.FS

type Skill struct {
	Name        string `json:"name"`
	Description string `json:"description"`
	Source      string `json:"source"` // embutida | usuário | projeto | plugin:<nome>
	Dir         string `json:"dir,omitempty"`
	Enabled     bool   `json:"enabled"`
	Removable   bool   `json:"removable"`
	body        string
}

type Plugin struct {
	Name        string             `json:"name"`
	Description string             `json:"description"`
	Dir         string             `json:"dir"`
	MCP         []config.MCPServer `json:"mcp"`
	Skills      int                `json:"skills"`
	Commands    int                `json:"commands"`
	Agents      int                `json:"agents"`
	Enabled     bool               `json:"enabled"`
}

var nameRe = regexp.MustCompile(`^[a-z0-9][a-z0-9-]{0,63}$`)

// Parse lê o cabeçalho (entre ---) e devolve nome, descrição e corpo.
func Parse(text string) (name, desc, body string, err error) {
	head, body, err := frontmatter(text)
	if err != nil {
		return "", "", "", err
	}
	name, desc = head["name"], head["description"]
	if name == "" || desc == "" {
		return "", "", "", errors.New("SKILL.md precisa de name e description")
	}
	return name, desc, body, nil
}

// frontmatter lê o cabeçalho YAML simples (chave: valor, e valores em várias
// linhas com > ou |) entre --- e devolve as chaves e o corpo.
func frontmatter(text string) (map[string]string, string, error) {
	text = strings.TrimPrefix(strings.ReplaceAll(text, "\r\n", "\n"), "\ufeff")
	if !strings.HasPrefix(text, "---\n") {
		return nil, "", errors.New("arquivo sem cabeçalho (---)")
	}
	end := strings.Index(text[4:], "\n---")
	if end < 0 {
		return nil, "", errors.New("cabeçalho não fecha (---)")
	}
	head, body := text[4:4+end], strings.TrimSpace(text[4+end+4:])
	out := map[string]string{}
	lines := strings.Split(head, "\n")
	for i := 0; i < len(lines); i++ {
		k, v, ok := strings.Cut(lines[i], ":")
		if !ok || strings.HasPrefix(lines[i], " ") {
			continue
		}
		v = strings.TrimSpace(v)
		if v == ">" || v == "|" || v == ">-" || v == "|-" { // valor em várias linhas
			var parts []string
			for i+1 < len(lines) && (strings.HasPrefix(lines[i+1], " ") || lines[i+1] == "") {
				i++
				parts = append(parts, strings.TrimSpace(lines[i]))
			}
			v = strings.TrimSpace(strings.Join(parts, " "))
		}
		out[strings.TrimSpace(k)] = strings.Trim(v, `"'`)
	}
	return out, body, nil
}

func loadDir(dir, source string, removable bool) []Skill {
	var out []Skill
	entries, err := os.ReadDir(dir)
	if err != nil {
		return nil
	}
	for _, e := range entries {
		if !isDirOrSymlinkToDir(dir, e) {
			continue
		}
		b, err := os.ReadFile(filepath.Join(dir, e.Name(), "SKILL.md"))
		if err != nil {
			continue
		}
		name, desc, body, err := Parse(string(b))
		if err != nil {
			continue
		}
		out = append(out, Skill{Name: name, Description: desc, Source: source,
			Dir: filepath.Join(dir, e.Name()), Removable: removable, body: body})
	}
	return out
}

// isDirOrSymlinkToDir: os.ReadDir não segue links, então uma pasta de skill
// symlinkada (comum em instaladores cross-agent, como o skills.sh) apareceria
// como "não é pasta" sem isto.
func isDirOrSymlinkToDir(dir string, e os.DirEntry) bool {
	if e.IsDir() {
		return true
	}
	if e.Type()&fs.ModeSymlink == 0 {
		return false
	}
	st, err := os.Stat(filepath.Join(dir, e.Name()))
	return err == nil && st.IsDir()
}

func loadBuiltin() []Skill {
	var out []Skill
	entries, _ := builtin.ReadDir("builtin")
	for _, e := range entries {
		b, err := builtin.ReadFile("builtin/" + e.Name() + "/SKILL.md")
		if err != nil {
			continue
		}
		if name, desc, body, err := Parse(string(b)); err == nil {
			out = append(out, Skill{Name: name, Description: desc, Source: "embutida", body: body})
		}
	}
	return out
}

// Dirs: onde ficam as skills e plugins instalados pelo usuário.
func SkillsDir(dataDir string) string  { return filepath.Join(dataDir, "skills") }
func PluginsDir(dataDir string) string { return filepath.Join(dataDir, "plugins") }

// Plugins lista os plugins instalados (pasta com plugin.json).
func Plugins(dataDir string, disabled map[string]bool) []Plugin {
	var out []Plugin
	entries, _ := os.ReadDir(PluginsDir(dataDir))
	for _, e := range entries {
		if !e.IsDir() {
			continue
		}
		dir := filepath.Join(PluginsDir(dataDir), e.Name())
		p, err := readPlugin(dir)
		if err != nil {
			continue
		}
		p.Enabled = !disabled["plugin:"+p.Name]
		out = append(out, p)
	}
	sort.Slice(out, func(i, j int) bool { return out[i].Name < out[j].Name })
	return out
}

// plugin.json (ou .claude-plugin/plugin.json) com name, description e, se
// quiser, mcpServers no formato {"nome": {"command", "args", "url"}}.
func readPlugin(dir string) (Plugin, error) {
	var raw []byte
	var err error
	for _, f := range []string{"plugin.json", filepath.Join(".claude-plugin", "plugin.json")} {
		if raw, err = os.ReadFile(filepath.Join(dir, f)); err == nil {
			break
		}
	}
	if err != nil {
		return Plugin{}, err
	}
	var pj struct {
		Name        string `json:"name"`
		Description string `json:"description"`
		MCPServers  map[string]struct {
			Command string   `json:"command"`
			Args    []string `json:"args"`
			URL     string   `json:"url"`
		} `json:"mcpServers"`
	}
	if err := json.Unmarshal(raw, &pj); err != nil || pj.Name == "" {
		return Plugin{}, fmt.Errorf("plugin.json inválido em %s", dir)
	}
	if b, err := os.ReadFile(filepath.Join(dir, ".mcp.json")); err == nil { // formato do Claude Code
		var mj struct {
			MCPServers map[string]struct {
				Command string   `json:"command"`
				Args    []string `json:"args"`
				URL     string   `json:"url"`
			} `json:"mcpServers"`
		}
		if json.Unmarshal(b, &mj) == nil {
			if pj.MCPServers == nil {
				pj.MCPServers = mj.MCPServers
			} else {
				for k, v := range mj.MCPServers {
					pj.MCPServers[k] = v
				}
			}
		}
	}
	p := Plugin{Name: pj.Name, Description: pj.Description, Dir: dir}
	for name, s := range pj.MCPServers {
		p.MCP = append(p.MCP, config.MCPServer{Name: pj.Name + "-" + name, Command: s.Command, Args: s.Args, URL: s.URL, Enabled: true})
	}
	sort.Slice(p.MCP, func(i, j int) bool { return p.MCP[i].Name < p.MCP[j].Name })
	p.Skills = len(loadDir(filepath.Join(dir, "skills"), "", false))
	p.Commands = len(loadCommands(filepath.Join(dir, "commands"), ""))
	p.Agents = len(loadAssistants(filepath.Join(dir, "agents"), ""))
	return p, nil
}

// SharedDir: a pasta compartilhada entre agentes (~/.agents/skills), usada por
// instaladores como o skills.sh — o mesmo skill symlinkado em Claude Code, Codex,
// Cursor etc. acaba disponível no Fábrica também, sem precisar reinstalar.
func SharedDir() string {
	home, err := os.UserHomeDir()
	if err != nil {
		return ""
	}
	return filepath.Join(home, ".agents", "skills")
}

// All junta as skills na ordem de prioridade: projeto > compartilhada (~/.agents/skills,
// de instaladores como o skills.sh) > usuário > plugins > embutidas (o mesmo nome mais
// acima esconde os de baixo). disabled usa o nome da skill.
func All(projectRoot, dataDir string, disabled map[string]bool) []Skill {
	var groups [][]Skill
	if projectRoot != "" {
		for _, d := range []string{filepath.Join(".agents", "skills"), filepath.Join(".claude", "skills")} {
			groups = append(groups, loadDir(filepath.Join(projectRoot, d), "projeto", false))
		}
	}
	if shared := SharedDir(); shared != "" {
		groups = append(groups, loadDir(shared, "compartilhada", false))
	}
	groups = append(groups, loadDir(SkillsDir(dataDir), "usuário", true))
	for _, p := range Plugins(dataDir, disabled) {
		if p.Enabled {
			groups = append(groups, loadDir(filepath.Join(p.Dir, "skills"), "plugin:"+p.Name, false))
		}
	}
	groups = append(groups, loadBuiltin())
	seen := map[string]bool{}
	var out []Skill
	for _, g := range groups {
		for _, s := range g {
			if seen[s.Name] {
				continue
			}
			seen[s.Name] = true
			s.Enabled = !disabled[s.Name]
			out = append(out, s)
		}
	}
	sort.SliceStable(out, func(i, j int) bool { return out[i].Name < out[j].Name })
	return out
}

// Body devolve as instruções da skill (e a lista de arquivos extras da pasta).
func (s Skill) Body() string {
	if s.Dir == "" {
		return s.body
	}
	var extra []string
	_ = filepath.WalkDir(s.Dir, func(p string, d fs.DirEntry, err error) error {
		if err == nil && !d.IsDir() && filepath.Base(p) != "SKILL.md" && len(extra) < 40 {
			rel, _ := filepath.Rel(s.Dir, p)
			extra = append(extra, filepath.ToSlash(rel))
		}
		return nil
	})
	out := s.body
	if len(extra) > 0 {
		out += fmt.Sprintf("\n\n[Arquivos da skill em %s (leia com read_file se precisar): %s]", s.Dir, strings.Join(extra, ", "))
	}
	return out
}

// Find procura uma skill ativa pelo nome.
func Find(list []Skill, name string) (Skill, bool) {
	name = strings.TrimPrefix(strings.ToLower(strings.TrimSpace(name)), "/")
	for _, s := range list {
		if s.Name == name && s.Enabled {
			return s, true
		}
	}
	return Skill{}, false
}

// Catalog é o trecho do prompt com as skills ativas (nome: descrição).
func Catalog(list []Skill, limit int) string {
	var sb strings.Builder
	for _, s := range list {
		if !s.Enabled {
			continue
		}
		d := s.Description
		if len(d) > 220 {
			d = d[:220] + "…"
		}
		line := fmt.Sprintf("- %s: %s\n", s.Name, d)
		if sb.Len()+len(line) > limit {
			sb.WriteString("[… mais skills]\n")
			break
		}
		sb.WriteString(line)
	}
	return sb.String()
}
