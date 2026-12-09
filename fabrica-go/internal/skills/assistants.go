package skills

import (
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strings"
)

// Assistant é um "jeito de trabalhar" escolhido antes do pedido, como os
// assistentes do AionUi e os subagentes do Claude Code: regras que entram em
// cada tarefa e as skills que combinam com ele.
// Formato do arquivo (o mesmo de .claude/agents/*.md):
//
//	---
//	name: revisor
//	description: Revisa o código e aponta bugs
//	icon: 🔍
//	skills: revisar-codigo, escrever-testes
//	---
//	regras em Markdown…
type Assistant struct {
	ID          string   `json:"id"`
	Name        string   `json:"name"`
	Icon        string   `json:"icon"`
	Description string   `json:"description"`
	Skills      []string `json:"skills,omitempty"`
	Source      string   `json:"source"` // embutido | usuário | projeto | plugin:<nome>
	Rules       string   `json:"-"`
}

// Default é o assistente de sempre: sem regras extras.
const Default = "programador"

var builtinAssistants = []Assistant{
	{ID: Default, Name: "Programador", Icon: "🛠", Description: "Faz o que você pedir no código: cria, corrige e testa"},
	{ID: "revisor", Name: "Revisor", Icon: "🔍", Skills: []string{"revisar-codigo"},
		Description: "Lê o código procurando bugs e riscos e corrige o que for seguro",
		Rules: "Antes de mudar, leia os arquivos envolvidos e liste os problemas que achou (arquivo e linha). " +
			"Corrija só o que tiver certeza, com mudanças pequenas, e explique no resumo o que ficou de fora."},
	{ID: "testador", Name: "Testador", Icon: "🧪", Skills: []string{"escrever-testes"},
		Description: "Escreve e conserta testes, sem enfraquecer nenhum",
		Rules: "Priorize testes: escreva testes para o comportamento pedido, rode run_gates e só então mude o código. " +
			"Nunca apague nem afrouxe um teste para ele passar."},
	{ID: "planejador", Name: "Planejador", Icon: "🗺", Skills: []string{"refatorar"},
		Description: "Para pedidos grandes: divide em etapas num PLANO.md e faz uma por vez",
		Rules: "Trabalhe com um plano em arquivo. Se PLANO.md não existir, crie com o objetivo e uma lista de etapas pequenas " +
			"(- [ ] etapa). Faça só a próxima etapa não marcada, rode os testes, marque - [x] e termine dizendo qual é a próxima. " +
			"Assim o usuário pode escrever \"prosseguir\" para a etapa seguinte."},
	{ID: "documentador", Name: "Documentador", Icon: "📝",
		Description: "Escreve README, AGENTS.md, comentários e guias",
		Rules: "Documente o que o código realmente faz (leia antes). Texto em português, direto, com exemplos de uso. " +
			"Não mude o comportamento do código."},
	{ID: "seguranca", Name: "Segurança", Icon: "🛡", Skills: []string{"auditar-seguranca"},
		Description: "Procura senhas no código, entradas sem validação e dependências velhas",
		Rules: "Foque em segurança: segredos no código, injeção, validação de entrada, permissões e dependências. " +
			"Para cada achado diga arquivo, risco e correção; corrija os de risco alto quando a correção for simples."},
}

func AssistantsDir(dataDir string) string { return filepath.Join(dataDir, "assistentes") }

func loadAssistants(dir, source string) []Assistant {
	entries, err := os.ReadDir(dir)
	if err != nil {
		return nil
	}
	var out []Assistant
	for _, e := range entries {
		if e.IsDir() || !strings.EqualFold(filepath.Ext(e.Name()), ".md") {
			continue
		}
		b, err := os.ReadFile(filepath.Join(dir, e.Name()))
		if err != nil {
			continue
		}
		head, body, err := frontmatter(string(b))
		if err != nil {
			continue
		}
		id := strings.TrimSuffix(e.Name(), filepath.Ext(e.Name()))
		if head["name"] != "" {
			id = head["name"]
		}
		a := Assistant{ID: id, Name: title(id), Icon: head["icon"], Description: head["description"],
			Source: source, Rules: body}
		if a.Icon == "" {
			a.Icon = "🤖"
		}
		for _, s := range strings.Split(head["skills"], ",") {
			if s = strings.TrimSpace(s); s != "" {
				a.Skills = append(a.Skills, s)
			}
		}
		out = append(out, a)
	}
	return out
}

// title: "code-reviewer" → "Code reviewer".
func title(id string) string {
	s := strings.ReplaceAll(strings.ReplaceAll(id, "-", " "), "_", " ")
	if s == "" {
		return id
	}
	r := []rune(s)
	return strings.ToUpper(string(r[0])) + string(r[1:])
}

// Assistants junta os assistentes: projeto (.claude/agents, .agents/assistentes)
// > usuário > plugins (agents/) > embutidos.
func Assistants(projectRoot, dataDir string, disabled map[string]bool) []Assistant {
	var groups [][]Assistant
	if projectRoot != "" {
		groups = append(groups, loadAssistants(filepath.Join(projectRoot, ".claude", "agents"), "projeto"),
			loadAssistants(filepath.Join(projectRoot, ".agents", "assistentes"), "projeto"))
	}
	groups = append(groups, loadAssistants(AssistantsDir(dataDir), "usuário"))
	for _, p := range Plugins(dataDir, disabled) {
		if p.Enabled {
			groups = append(groups, loadAssistants(filepath.Join(p.Dir, "agents"), "plugin:"+p.Name))
		}
	}
	var builtin []Assistant
	for _, a := range builtinAssistants {
		a.Source = "embutido"
		builtin = append(builtin, a)
	}
	seen := map[string]bool{}
	var out []Assistant
	for _, g := range groups {
		for _, a := range g {
			if !seen[a.ID] {
				seen[a.ID] = true
				out = append(out, a)
			}
		}
	}
	sort.SliceStable(out, func(i, j int) bool { return out[i].Name < out[j].Name })
	var all []Assistant
	for _, a := range builtin {
		if !seen[a.ID] {
			all = append(all, a)
		}
	}
	return append(all, out...) // embutidos primeiro, na ordem acima
}

// FindAssistant devolve o assistente pelo id (ou o padrão).
func FindAssistant(list []Assistant, id string) Assistant {
	for _, a := range list {
		if a.ID == id {
			return a
		}
	}
	for _, a := range list {
		if a.ID == Default {
			return a
		}
	}
	return Assistant{ID: Default, Name: "Programador", Icon: "🛠"}
}

// Instructions é o texto que entra nas regras da tarefa.
func (a Assistant) Instructions() string {
	if a.Rules == "" && len(a.Skills) == 0 {
		return ""
	}
	s := "ASSISTENTE: " + a.Name + " — " + a.Description + "\n" + a.Rules
	if len(a.Skills) > 0 {
		s += "\nSkills deste assistente (leia com use_skill quando servirem): " + strings.Join(a.Skills, ", ")
	}
	return s + "\n"
}

// Command é um comando de barra no formato do Claude Code (commands/*.md):
// "/nome texto" vira uma tarefa com o corpo do arquivo, trocando $ARGUMENTS
// (e $1, $2…) pelo texto.
type Command struct {
	Name        string `json:"name"`
	Description string `json:"description"`
	Hint        string `json:"hint,omitempty"`
	Source      string `json:"source"`
	body        string
}

func CommandsDir(dataDir string) string { return filepath.Join(dataDir, "comandos") }

func loadCommands(dir, source string) []Command {
	var out []Command
	_ = filepath.WalkDir(dir, func(p string, d os.DirEntry, err error) error {
		if err != nil || d.IsDir() || !strings.EqualFold(filepath.Ext(p), ".md") {
			return nil
		}
		b, err := os.ReadFile(p)
		if err != nil {
			return nil
		}
		head, body, err := frontmatter(string(b))
		if err != nil { // comando sem cabeçalho também vale
			head, body = map[string]string{}, strings.TrimSpace(string(b))
		}
		rel, _ := filepath.Rel(dir, p)
		name := strings.ReplaceAll(strings.TrimSuffix(filepath.ToSlash(rel), filepath.Ext(rel)), "/", ":")
		desc := head["description"]
		if desc == "" {
			desc, _, _ = strings.Cut(body, "\n")
		}
		out = append(out, Command{Name: name, Description: clipLine(desc, 120), Hint: head["argument-hint"], Source: source, body: body})
		return nil
	})
	return out
}

func clipLine(s string, n int) string {
	if r := []rune(strings.TrimSpace(s)); len(r) > n {
		return string(r[:n]) + "…"
	}
	return strings.TrimSpace(s)
}

// Commands junta os comandos: projeto (.claude/commands) > usuário > plugins.
func Commands(projectRoot, dataDir string, disabled map[string]bool) []Command {
	var groups [][]Command
	if projectRoot != "" {
		groups = append(groups, loadCommands(filepath.Join(projectRoot, ".claude", "commands"), "projeto"))
	}
	groups = append(groups, loadCommands(CommandsDir(dataDir), "usuário"))
	for _, p := range Plugins(dataDir, disabled) {
		if p.Enabled {
			groups = append(groups, loadCommands(filepath.Join(p.Dir, "commands"), "plugin:"+p.Name))
		}
	}
	seen := map[string]bool{}
	var out []Command
	for _, g := range groups {
		for _, c := range g {
			if !seen[c.Name] {
				seen[c.Name] = true
				out = append(out, c)
			}
		}
	}
	sort.Slice(out, func(i, j int) bool { return out[i].Name < out[j].Name })
	return out
}

var argN = regexp.MustCompile(`\$([1-9])`)

// Expand troca $ARGUMENTS e $1…$9 pelo texto digitado depois do comando.
func (c Command) Expand(args string) string {
	args = strings.TrimSpace(args)
	words := strings.Fields(args)
	body := strings.ReplaceAll(c.body, "$ARGUMENTS", args)
	body = argN.ReplaceAllStringFunc(body, func(m string) string {
		i := int(m[1] - '1')
		if i < len(words) {
			return words[i]
		}
		return ""
	})
	if args != "" && !strings.Contains(c.body, "$ARGUMENTS") && !argN.MatchString(c.body) {
		body += "\n\nPEDIDO: " + args
	}
	return body
}

// FindCommand procura um comando pelo nome.
func FindCommand(list []Command, name string) (Command, bool) {
	for _, c := range list {
		if c.Name == name {
			return c, true
		}
	}
	return Command{}, false
}
