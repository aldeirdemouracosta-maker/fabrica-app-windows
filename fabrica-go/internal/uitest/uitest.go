// Package uitest é a skill "testar a tela": descobre o tipo de programa e
// monta o pedido para o agente escrever testes de tela com a ferramenta certa
// (pygame sem janela, pytest-qt, tkinter, pywinauto ou Playwright).
package uitest

import (
	_ "embed"
	"io/fs"
	"os"
	"path/filepath"
	"strings"

	"fabrica/internal/gates"
	"fabrica/internal/workspace"
)

//go:embed modelo_pygame.py
var modeloPygame string

//go:embed modelo_qt.py
var modeloQt string

//go:embed modelo_tkinter.py
var modeloTk string

//go:embed modelo_windows.py
var modeloWindows string

//go:embed modelo_web.js
var modeloWeb string

type Recipe struct {
	Kind    string // pygame | qt | tkinter | windows | web
	Name    string // para a tela
	Tool    string
	File    string // onde o teste fica
	Install string // comando para instalar a ferramenta ("" = nada)
	Model   string
	Advice  string
}

// Detect olha o projeto e escolhe a receita. ok=false se não achou interface.
func Detect(root string) (Recipe, bool) {
	py := strings.Join(gates.Python(root), " ")
	imports := scanPython(root)
	switch {
	case imports["pygame"]:
		return Recipe{Kind: "pygame", Name: "jogo em pygame", Tool: "pygame sem janela (driver dummy) + teclas simuladas",
			File: "tests/test_tela.py", Install: py + " -m pip install pytest pygame", Model: modeloPygame,
			Advice: "Jogo não tem botões do sistema: simule teclas/cliques com pygame.event.post e confira o estado " +
				"(posição, pontos, vidas, se o jogo acabou). Se toda a lógica estiver dentro do laço principal, " +
				"separe com cuidado numa classe com métodos tratar(evento) e passo(), sem mudar o comportamento."}, true
	case imports["PySide6"] || imports["PyQt6"] || imports["PyQt5"] || imports["PySide2"]:
		return Recipe{Kind: "qt", Name: "janela Qt (PySide/PyQt)", Tool: "pytest-qt (cliques sem abrir janela)",
			File: "tests/test_tela.py", Install: py + " -m pip install pytest pytest-qt", Model: modeloQt,
			Advice: "Ache os botões com findChildren(QPushButton) pelo texto e clique com qtbot.mouseClick; " +
				"preencha campos com qtbot.keyClicks; confira textos de QLabel e janelas abertas."}, true
	case imports["tkinter"]:
		return Recipe{Kind: "tkinter", Name: "janela tkinter", Tool: "tkinter (invoke nos botões)",
			File: "tests/test_tela.py", Install: py + " -m pip install pytest", Model: modeloTk,
			Advice: "Ache os botões pelo texto percorrendo winfo_children e use invoke(); para campos, " +
				"use insert() em Entry; confira o texto de Labels com cget('text')."}, true
	case isWeb(root):
		return Recipe{Kind: "web", Name: "site / app web", Tool: "Playwright Test",
			File: "tests/tela.spec.js", Install: "npm i -D @playwright/test && npx playwright install chromium",
			Model: modeloWeb,
			Advice: "Use getByRole('button', { name }) e getByText para achar elementos; acrescente o script " +
				"\"test:tela\": \"playwright test\" no package.json. Se o robô de tela (Navegador.*) estiver " +
				"disponível, use-o antes para conhecer a página."}, true
	case isWindowsDesktop(root):
		return Recipe{Kind: "windows", Name: "programa de janela do Windows", Tool: "pywinauto",
			File: "tests/test_tela.py", Install: py + " -m pip install pytest pywinauto", Model: modeloWindows,
			Advice: "Abra o .exe com Application(backend='uia').start, ache os botões com child_window(title=..., " +
				"control_type='Button') e clique com click_input(). Só roda no Windows (o teste pula nos outros)."}, true
	}
	return Recipe{}, false
}

// Goal monta o pedido completo para o agente.
func (r Recipe) Goal(userText string) string {
	var sb strings.Builder
	sb.WriteString("Crie TESTES DE TELA para este projeto (" + r.Name + ") usando " + r.Tool +
		", no arquivo " + r.File + ". Teste cada botão/tecla/ação importante e confira o efeito na tela ou no estado.\n")
	sb.WriteString("Passos: 1) leia os arquivos principais e descubra as classes, botões e teclas reais; " +
		"2) escreva o teste adaptando o MODELO abaixo (troque nomes e textos pelos reais); 3) rode run_gates e corrija até passar.\n")
	if r.Install != "" {
		sb.WriteString("Se faltar a ferramenta, rode run_command: " + r.Install + "\n")
	}
	sb.WriteString(r.Advice + "\n")
	if strings.TrimSpace(userText) != "" {
		sb.WriteString("Pedido do usuário: " + userText + "\n")
	}
	sb.WriteString("MODELO:\n```\n" + r.Model + "```\n")
	return sb.String()
}

func scanPython(root string) map[string]bool {
	found := map[string]bool{}
	n := 0
	_ = filepath.WalkDir(root, func(p string, d fs.DirEntry, err error) error {
		if err != nil {
			return nil
		}
		if d.IsDir() {
			if p != root && (workspace.SkipDirs[d.Name()] || strings.HasPrefix(d.Name(), ".") || d.Name() == "tests") {
				return filepath.SkipDir
			}
			return nil
		}
		if !strings.HasSuffix(p, ".py") || n > 400 {
			return nil
		}
		n++
		b, err := os.ReadFile(p)
		if err != nil || len(b) > 512*1024 {
			return nil
		}
		for _, line := range strings.Split(string(b), "\n") {
			line = strings.TrimSpace(line)
			for _, lib := range []string{"pygame", "PySide6", "PyQt6", "PyQt5", "PySide2", "tkinter"} {
				if strings.HasPrefix(line, "import "+lib) || strings.HasPrefix(line, "from "+lib) {
					found[lib] = true
				}
			}
		}
		return nil
	})
	return found
}

func isWeb(root string) bool {
	if b, err := os.ReadFile(filepath.Join(root, "package.json")); err == nil {
		s := string(b)
		for _, w := range []string{`"react"`, `"vue"`, `"vite"`, `"next"`, `"svelte"`, `"@angular/core"`, `"express"`} {
			if strings.Contains(s, w) {
				return true
			}
		}
	}
	for _, f := range []string{"index.html", filepath.Join("public", "index.html"), filepath.Join("src", "index.html")} {
		if _, err := os.Stat(filepath.Join(root, f)); err == nil {
			return true
		}
	}
	return false
}

func isWindowsDesktop(root string) bool {
	m, _ := filepath.Glob(filepath.Join(root, "*.csproj"))
	if len(m) > 0 {
		return true
	}
	m, _ = filepath.Glob(filepath.Join(root, "*.sln"))
	return len(m) > 0
}
