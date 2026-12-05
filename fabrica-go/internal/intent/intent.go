// Package intent transforma pedidos em português em ações, sem gastar IA:
// "roda os testes" e "desfaz" são ações; frases no imperativo que pedem
// trabalho ("adicione…", "decompile…") viram tarefa do agente; o resto é conversa.
package intent

import (
	"regexp"
	"strings"
)

const (
	Chat      = "chat"
	Objective = "objective"
	FixTests  = "fix_tests"
	RunTests  = "run_tests"
	Undo      = "undo"
	Apply     = "apply"
	Reject    = "reject"
	Init      = "init"
	Clear     = "clear"
	UITest    = "ui_test" // testes de tela do programa (skill "testar a tela")
	Analyze   = "analyze" // pergunta sobre o estado do projeto: a IA lê e testa antes de responder
)

var accents = strings.NewReplacer(
	"á", "a", "à", "a", "â", "a", "ã", "a", "ä", "a", "é", "e", "ê", "e", "è", "e",
	"í", "i", "ì", "i", "î", "i", "ó", "o", "ô", "o", "õ", "o", "ò", "o", "ö", "o",
	"ú", "u", "ù", "u", "û", "u", "ü", "u", "ç", "c",
)

func Plain(s string) string { return strings.TrimSpace(accents.Replace(strings.ToLower(s))) }

// Pedido de teste de tela sem endereço de site: vira a skill "testar a tela".
// Com site/http/localhost, fica com o robô de tela (Objective).
var uiTestRe = regexp.MustCompile(`^(test\w*|cri\w*|ger\w*|escrev\w*|faca|faz|adicion\w*)\b.*\b(tela|botoes|botao|interface|janela|cliques?|teclas?)\b`)
var webRe = regexp.MustCompile(`\b(site|pagina|navegador|http|https|localhost|www)\b`)

var rules = []struct {
	kind string
	re   *regexp.Regexp
}{
	{FixTests, regexp.MustCompile(`^(corrij\w*|corrig\w*|conserte|consert\w*|arrum\w*|faca|faz)\b(\s+\w+){0,3}\s+(os\s+)?(testes|gates)\b`)},
	{RunTests, regexp.MustCompile(`^(roda|rode|rodar|executa|execute|executar|testa|testar|verifica|verifique)\b.*\b(testes?|gates?|projeto)\b`)},
	{Undo, regexp.MustCompile(`^(desfaz|desfaca|desfazer|volta|voltar|reverte|reverter|rollback)\b`)},
	{Apply, regexp.MustCompile(`^(aplica|aplique|aplicar|aceita|aceite|aceitar|pode aplicar)\b`)},
	{Reject, regexp.MustCompile(`^(rejeita|rejeite|rejeitar|descarta|descarte|descartar)\b`)},
	{Clear, regexp.MustCompile(`^(limpa|limpe|limpar|apaga|apague|apagar|remove|remova)\b.*\b(tarefas|lista|historico)\b`)},
	{Init, regexp.MustCompile(`^(gera|gere|gerar|cria|crie|criar|atualiza|atualize)\b.*\bagents(\.md)?\b`)},
}

var objectiveVerbs = []string{
	"adicion", "acrescent", "cri", "implement", "corrij", "corrig", "consert", "arrum",
	"refator", "remov", "apag", "alter", "mud", "troqu", "troc", "renomei", "renome",
	"escrev", "faca", "faz", "melhor", "otimiz", "atualiz", "inclu", "separ", "extrai",
	"document", "traduz", "migr", "configur", "integr", "valid", "gere", "ger",
	"instal", "compil", "baix", "empacot", "prepar", "inici", "comec",
	// robô de tela
	"test", "abr", "cliq", "naveg", "verifiq", "confir", "preench", "entr",
	// engenharia reversa (Ghidra/ReVa)
	"decompil", "desmont", "investig", "explor", "descubr", "analis", "list", "encontr", "procur",
}

var analyzeRe = regexp.MustCompile(`\b(pendenc\w*|o que (ainda )?falta|falta (algo|alguma coisa|para|pra)|funciona(ndo)?\b|esta (funcionando|quebrad\w*|rodando)|` +
	`(tem|ha|existe\w*|possui) (algum |alguma )?(erro|bug|problema|falha)s?|quais (sao )?(os |as )?(erros|bugs|problemas|falhas)|` +
	`o que (esta|ta) (errado|quebrado|faltando)|^(analise|avalie|revise|diagnostique|examine)\b|diagnostico)`)

// changeRe: o pedido também manda mudar algo ("analise e corrija…") — aí é tarefa normal.
var changeRe = regexp.MustCompile(`\b(corrij\w*|corrig\w*|consert\w*|arrum\w*|torn\w*|adicion\w*|implement\w*|resolv\w*|melhor\w*|refator\w*|cri[ea]\w*|faca|faz)\b`)

// fileRefRe: cita um arquivo de código/texto ("caixa/app.py", "main.go"). Uma
// pergunta que nomeia um arquivo precisa lê-lo, então vira análise, não conversa.
var fileRefRe = regexp.MustCompile(`(?i)[\w./\\-]*\w\.(go|py|js|jsx|ts|tsx|mjs|cjs|java|kt|c|cc|cpp|h|hpp|rb|rs|php|cs|swift|html?|css|scss|json|ya?ml|toml|ini|cfg|md|txt|sh|sql|vue|svelte|lua|dart|pl)\b`)

// changeVerbRe: verbos que pedem MUDAR o código, sem o ambíguo "faz/faça"
// (em "o que X faz?" o "faz" é "does", não um pedido de mudança).
var changeVerbRe = regexp.MustCompile(`\b(corrij\w*|corrig\w*|consert\w*|arrum\w*|adicion\w*|implement\w*|resolv\w*|melhor\w*|refator\w*|remov\w*|apag\w*|alter\w*|mud\w*|troqu\w*|renomei\w*|escrev\w*|cri[ea]\w*)\b`)

var continueVerbs = []string{"prossig", "prosseg", "continu", "siga", "segu", "manda", "vai", "bora", "execut", "faca", "faz"}

type Intent struct {
	Kind string
	Text string
}

var fillers = map[string]bool{"agora": true, "então": true, "entao": true, "ok": true, "beleza": true,
	"certo": true, "sim": true, "pode": true, "por": true, "e": true, "também": true, "tambem": true, "depois": true}

func Detect(text string) Intent {
	raw := strings.TrimSpace(text)
	p := Plain(raw)
	if p == "" {
		return Intent{Chat, raw}
	}
	// "quais pendências ele tem?", "o jogo funciona?", "tem erros?": precisa ler o código
	if analyzeRe.MatchString(p) && !changeRe.MatchString(p) {
		return Intent{Analyze, raw}
	}
	if strings.HasSuffix(p, "?") {
		// "o que o caixa/app.py faz?": pergunta sobre um arquivo específico →
		// precisa ler o arquivo (a conversa não lê), então vira análise. Mas
		// "pode adicionar X no app.py?" pede mudança: deixa seguir para conversa.
		if fileRefRe.MatchString(p) && !changeVerbRe.MatchString(p) {
			return Intent{Analyze, raw}
		}
		return Intent{Chat, raw}
	}
	for _, r := range rules {
		if r.re.MatchString(p) {
			return Intent{r.kind, raw}
		}
	}
	if uiTestRe.MatchString(p) && !webRe.MatchString(p) {
		return Intent{UITest, raw}
	}
	words := strings.FieldsFunc(p, func(r rune) bool { return r == ' ' || r == ',' || r == ':' || r == ';' })
	// "agora faça…", "então corrija…", "por favor adicione…": o verbo vem depois
	for len(words) > 0 && fillers[words[0]] {
		words = words[1:]
	}
	if len(words) >= 2 && words[0] == "favor" {
		words = words[1:]
	}
	// "prosseguir", "continue", "pode seguir", "manda ver": continua o trabalho
	// anterior (a tarefa recebe a conversa recente como contexto)
	if len(words) >= 1 && len(words) <= 4 {
		for _, v := range continueVerbs {
			if strings.HasPrefix(words[0], v) {
				return Intent{Objective, raw}
			}
		}
	}
	if len(words) >= 3 {
		for _, v := range objectiveVerbs {
			if strings.HasPrefix(words[0], v) {
				return Intent{Objective, raw}
			}
		}
	}
	// "o teste TestAdd falha; corrija o bug em calc.go", "o login quebrou, arrume":
	// um relato seguido de uma ordem. A 1ª oração é só o relato; se alguma oração
	// seguinte COMEÇA com um verbo que manda mudar o código, é tarefa.
	if clauses := clauseRe.Split(p, -1); len(clauses) > 1 {
		for _, c := range clauses[1:] {
			w := strings.Fields(c)
			for len(w) > 0 && fillers[w[0]] {
				w = w[1:]
			}
			if len(w) >= 2 {
				for _, v := range orderVerbs {
					if strings.HasPrefix(w[0], v) {
						return Intent{Objective, raw}
					}
				}
			}
		}
	}
	return Intent{Chat, raw}
}

// clauseRe separa orações; orderVerbs são só verbos que mandam MUDAR o código
// (sem os ambíguos "faz", "test", "list", "analis"), para não puxar conversa.
var clauseRe = regexp.MustCompile(`[;,.\n]+`)

var orderVerbs = []string{
	"corrij", "corrig", "consert", "arrum", "resolv", "adicion", "implement", "refator",
	"remov", "apag", "alter", "mud", "troqu", "renomei", "escrev", "cri", "atualiz", "otimiz",
}
