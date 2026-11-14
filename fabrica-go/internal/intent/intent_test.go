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
