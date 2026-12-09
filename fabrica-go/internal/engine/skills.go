package engine

import (
	"context"
	"fmt"
	"runtime"
	"strings"

	"fabrica/internal/config"
	"fabrica/internal/desklinux"
	"fabrica/internal/deskwin"
	"fabrica/internal/skills"
	"fabrica/internal/strixaudit"
	"fabrica/internal/visual"
)

func disabledSet(cfg config.Config) map[string]bool {
	m := map[string]bool{}
	for _, d := range cfg.Disabled {
		m[d] = true
	}
	return m
}

// Skills lista as skills (todas, com Enabled) e os plugins instalados.
func (e *Engine) Skills() ([]skills.Skill, []skills.Plugin) {
	cfg := e.Config()
	dis := disabledSet(cfg)
	return skills.All(e.Project(), e.dataDir, dis), skills.Plugins(e.dataDir, dis)
}

func (e *Engine) activeSkills() []skills.Skill {
	all, _ := e.Skills()
	var out []skills.Skill
	for _, s := range all {
		if s.Enabled {
			out = append(out, s)
		}
	}
	return out
}

// mcpServers: os servidores dos Ajustes mais os dos plugins ativos.
func (e *Engine) mcpServers(cfg config.Config) []config.MCPServer {
	out := append([]config.MCPServer{}, cfg.MCP...)
	for i := range out { // o robô visual usa o modelo de visão dos Ajustes
		if out[i].Name == visual.Name {
			out[i].Env = cfg.Vision.Env()
		}
		if out[i].Name == strixaudit.Name { // a auditoria só examina as pastas do Fábrica
			out[i].Env = cfg.Strix.Env(e.strixRoots(cfg))
		}
	}
	for _, p := range skills.Plugins(e.dataDir, disabledSet(cfg)) {
		if p.Enabled {
			out = append(out, p.MCP...)
		}
	}
	return out
}

// ensureDesktopRobot materializa o robô de tela de programas de janela do
// sistema atual (Windows: pywinauto; Linux: dogtail/AT-SPI) e o registra na
// config, desligado (como o Navegador). Cada robô só opera no seu sistema.
func (e *Engine) ensureDesktopRobot() {
	e.ensureVisualRobot()
	e.ensureStrixAudit()
	var name string
	var server config.MCPServer
	switch runtime.GOOS {
	case "windows":
		path, err := deskwin.Materialize(e.MCP.WorkDir)
		if err != nil {
			return
		}
		name, server = deskwin.Name, deskwin.Server(path)
	case "linux":
		path, err := desklinux.Materialize(e.MCP.WorkDir)
		if err != nil {
			return
		}
		name, server = desklinux.Name, desklinux.Server(path)
	default:
		return
	}
	e.mu.Lock()
	has := false
	for _, s := range e.cfg.MCP {
		if s.Name == name {
			has = true
			break
		}
	}
	if !has {
		e.cfg.MCP = append(e.cfg.MCP, server)
	}
	cfg := e.cfg
	e.mu.Unlock()
	_ = e.store.Save(cfg)
}

// SetEnabled liga/desliga uma skill (pelo nome) ou um plugin ("plugin:<nome>").
func (e *Engine) SetEnabled(name string, on bool) error {
	cfg := e.Config()
	var kept []string
	for _, d := range cfg.Disabled {
		if d != name {
			kept = append(kept, d)
		}
	}
	if !on {
		kept = append(kept, name)
	}
	cfg.Disabled = kept
	return e.SaveConfig(cfg)
}

// InstallSkills instala de um link do GitHub, .zip ou pasta. Plugin que roda
// programas (servidores MCP por comando) só fica instalado com a sua permissão.
func (e *Engine) InstallSkills(src string) (skills.Installed, error) {
	res, err := skills.Install(src, e.dataDir)
	if err != nil {
		return res, err
	}
	for _, name := range res.Plugins {
		for _, p := range skills.Plugins(e.dataDir, nil) {
			if p.Name != name {
				continue
			}
			var cmds []string
			for _, s := range p.MCP {
				if s.Command != "" {
					cmds = append(cmds, s.Command+" "+strings.Join(s.Args, " "))
				}
			}
			if len(cmds) > 0 && !e.ui.Confirm("Plugin roda programas",
				fmt.Sprintf("O plugin %s vai rodar no seu computador:\n\n%s\n\nInstalar?", name, strings.Join(cmds, "\n"))) {
				_ = skills.Remove(e.dataDir, "plugin:"+name)
				return skills.Installed{}, fmt.Errorf("instalação do plugin %s cancelada", name)
			}
		}
	}
	cfg := e.Config()
	go e.MCP.Connect(context.Background(), e.mcpServers(cfg)) // ferramentas dos plugins novos
	e.ui.Emit("notice", fmt.Sprintf("Instalado: %d skill(s) %s %d plugin(s) %s",
		len(res.Skills), strings.Join(res.Skills, ", "), len(res.Plugins), strings.Join(res.Plugins, ", ")))
	return res, nil
}

// RemoveSkill apaga uma skill do usuário ou um plugin.
func (e *Engine) RemoveSkill(name string) error {
	if err := skills.Remove(e.dataDir, name); err != nil {
		return err
	}
	go e.MCP.Connect(context.Background(), e.mcpServers(e.Config()))
	return nil
}

// Assistants: os assistentes disponíveis (embutidos, do usuário, de plugins e do projeto).
func (e *Engine) Assistants() []skills.Assistant {
	return skills.Assistants(e.Project(), e.dataDir, disabledSet(e.Config()))
}

// Commands: os comandos de barra (formato commands/*.md do Claude Code).
func (e *Engine) Commands() []skills.Command {
	return skills.Commands(e.Project(), e.dataDir, disabledSet(e.Config()))
}

// assistant devolve o assistente escolhido (ou o padrão).
func (e *Engine) assistant(id string) skills.Assistant {
	return skills.FindAssistant(e.Assistants(), id)
}

// skillCommand: "/nome pedido" vira uma tarefa que segue o comando ou a skill.
func (e *Engine) skillCommand(text string) (handled bool, err error) {
	if !strings.HasPrefix(text, "/") {
		return false, nil
	}
	name, rest, _ := strings.Cut(strings.TrimPrefix(text, "/"), " ")
	if c, ok := skills.FindCommand(e.Commands(), name); ok {
		if e.Project() == "" {
			return true, config.ErrNoProject
		}
		e.AddTask(text, false, c.Expand(rest))
		return true, nil
	}
	sk, ok := skills.Find(e.activeSkills(), name)
	if !ok {
		return false, nil
	}
	if e.Project() == "" {
		return true, config.ErrNoProject
	}
	goal := "Siga a skill " + sk.Name + ".\nINSTRUÇÕES DA SKILL:\n" + sk.Body()
	if strings.TrimSpace(rest) != "" {
		goal += "\n\nPEDIDO: " + rest
	}
	e.AddTask(text, false, goal)
	return true, nil
}

// ensureVisualRobot materializa o robô visual (Midscene.js) e o registra
// desligado; o modelo de visão vem de cfg.Vision (ver mcpServers).
func (e *Engine) ensureVisualRobot() {
	path, err := visual.Materialize(e.MCP.WorkDir)
	if err != nil {
		return
	}
	e.mu.Lock()
	has := false
	for i, s := range e.cfg.MCP {
		if s.Name == visual.Name {
			has = true
			e.cfg.MCP[i].Args = []string{path} // o caminho muda entre instalações
		}
	}
	if !has {
		e.cfg.MCP = append(e.cfg.MCP, visual.Server(path))
	}
	cfg := e.cfg
	e.mu.Unlock()
	_ = e.store.Save(cfg)
}

// strixRoots são as pastas que a auditoria de segurança pode examinar: o projeto
// aberto, a pasta de projetos e as pastas liberadas nos Ajustes.
func (e *Engine) strixRoots(cfg config.Config) []string {
	var roots []string
	if e.ws != nil && e.ws.Root != "" {
		roots = append(roots, e.ws.Root)
	}
	if d := cfg.ProjectsFolder(); d != "" {
		roots = append(roots, d)
	}
	return append(roots, cfg.AllowedDirs...)
}

// ensureStrixAudit materializa a auditoria de segurança (Strix) e a registra
// desligada; o modelo de IA vem de cfg.Strix (ver mcpServers).
func (e *Engine) ensureStrixAudit() {
	path, err := strixaudit.Materialize(e.MCP.WorkDir)
	if err != nil {
		return
	}
	e.mu.Lock()
	has := false
	for i, s := range e.cfg.MCP {
		if s.Name == strixaudit.Name {
			has = true
			e.cfg.MCP[i].Args = []string{path}
		}
	}
	if !has {
		e.cfg.MCP = append(e.cfg.MCP, strixaudit.Server(path))
	}
	cfg := e.cfg
	e.mu.Unlock()
	_ = e.store.Save(cfg)
}
