package intent

import "testing"

func TestDetect(t *testing.T) {
	cases := map[string]string{
		"adicione um placar com recorde":     Objective,
		"Decompile a função main do binário": Objective,
		"corrija os testes":                  FixTests,
		"faça os testes passarem":            FixTests,
		"roda os testes":                     RunTests,
		"desfaz":                             Undo,
		"aplica":                             Apply,
		"descarta":                           Reject,
		"limpa as tarefas":                   Clear,
		"crie o AGENTS.md":                   Init,
		"crie testes de tela":                UITest,
		"teste todos os botões do jogo":      UITest,
		"teste as teclas do jogo":            UITest,
		"instale as dependências do projeto": Objective,
		"agora faça uma por uma":             Objective,
		"prosseguir":                         Objective,
		"quais pendencias para funcionamento ele ainda possui ?": Analyze,
		"o jogo funciona?":                              Analyze,
		"tem algum erro no projeto":                     Analyze,
		"analise o tatu escavador e torne funcional":    Objective,
		"pode continuar":                                Objective,
		"faça isso":                                     Objective,
		"por favor adicione um botão de sair":           Objective,
		"teste todos os botões do meu site":             Objective,
		"abra http://localhost:3000 e clique em Entrar": Objective,
		"o que este projeto faz?":                       Chat,
		"oi":                                            Chat,
		"adicione?":                                     Chat,
		"o que o caixa/app.py faz?":                     Analyze, // cita arquivo → lê
		"para que serve o main.go?":                     Analyze,
		"tem bug no dinheiro.py?":                        Analyze,
		"pode adicionar um log no app.py?":              Chat,    // pergunta que pede mudança não vira análise
		"qual a versão 3.5 do modelo?":                  Chat,    // número não é arquivo
	}
	for in, want := range cases {
		if got := Detect(in).Kind; got != want {
			t.Errorf("%q: %s, quero %s", in, got, want)
		}
	}
}

// Relato seguido de ordem ("X falha; corrija…") é tarefa, não conversa. Mas
// conversa comum com vírgulas e frases sem ordem continua conversa.
func TestReportFollowedByOrderIsTask(t *testing.T) {
	tasks := []string{
		"o teste TestAdd falha; corrija o bug em calc.go",
		"o login quebrou, arrume o formulário",
		"a tela fica branca. corrija o carregamento do app",
		"deu erro no build, resolva isso agora",
	}
	for _, s := range tasks {
		if got := Detect(s).Kind; got != Objective {
			t.Errorf("%q → %s, esperado objective", s, got)
		}
	}
	chats := []string{
		"obrigado, ficou ótimo",
		"não sei, talvez amanhã",
		"o app abre, mas demora",
		"bom dia, tudo bem",
		"o teste falha; por quê",
	}
	for _, s := range chats {
		if got := Detect(s).Kind; got != Chat {
			t.Errorf("%q → %s, esperado chat", s, got)
		}
	}
}
