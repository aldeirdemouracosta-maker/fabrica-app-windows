// Package envcheck olha o que está instalado na máquina para o Fábrica usar:
// IA local (CUDA/Vulkan), robô de desktop (dogtail/AT-SPI no Linux, pywinauto
// no Windows), robô de tela (Playwright), navegador e agentes externos.
// Só lê (LookPath e uma ou outra chamada "--version"); não instala nada.
package envcheck

import (
	"context"
	"os/exec"
	"runtime"
	"strings"
	"time"
)

// Item é uma ferramenta verificada.
type Item struct {
	Name     string `json:"name"`     // nome curto ("dogtail")
	Group    string `json:"group"`    // categoria ("Robô de desktop")
	Found    bool   `json:"found"`    // achou na máquina?
	Detail   string `json:"detail"`   // versão/caminho ou por que não achou
	Optional bool   `json:"optional"` // se faltar, não impede o uso básico
	Hint     string `json:"hint"`     // como instalar, quando falta
}

// Report é o resultado completo, já pronto para a tela.
type Report struct {
	OS    string `json:"os"`   // "linux", "windows", "darwin"
	Arch  string `json:"arch"` // "amd64"...
	Items []Item `json:"items"`
}

// look roda "cmd args..." com um tempo-limite curto e devolve a 1ª linha da saída.
func look(cmd string, args ...string) (string, bool) {
	if _, err := exec.LookPath(cmd); err != nil {
		return "", false
	}
	ctx, cancel := context.WithTimeout(context.Background(), 4*time.Second)
	defer cancel()
	out, err := exec.CommandContext(ctx, cmd, args...).CombinedOutput()
	line := strings.TrimSpace(firstLine(string(out)))
	if err != nil {
		// Achou o binário mas o --version falhou: ainda conta como presente.
		if line == "" {
			line = "instalado"
		}
		return line, true
	}
	if line == "" {
		line = "instalado"
	}
	return line, true
}

// have só checa se o binário existe no PATH.
func have(cmd string) (string, bool) {
	if p, err := exec.LookPath(cmd); err == nil {
		return p, true
	}
	return "", false
}

func firstLine(s string) string {
	if i := strings.IndexAny(s, "\r\n"); i >= 0 {
		return s[:i]
	}
	return s
}

// firstFound tenta uma lista de comandos e devolve o primeiro que existir.
func firstFound(cmds ...string) (string, bool) {
	for _, c := range cmds {
		if p, ok := have(c); ok {
			return p, true
		}
	}
	return "", false
}

// Run monta o relatório do ambiente atual.
func Run() Report {
	r := Report{OS: runtime.GOOS, Arch: runtime.GOARCH}
	add := func(it Item) { r.Items = append(r.Items, it) }

	// --- Básico: abrir a tela ---
	if runtime.GOOS == "linux" {
		detail, ok := firstFound("xdg-open", "sensible-browser", "gio")
		add(Item{Name: "Abrir navegador", Group: "Básico", Found: ok, Detail: detail,
			Hint: "sudo apt install xdg-utils"})
		b, okb := firstFound("firefox", "chromium", "chromium-browser", "google-chrome", "brave-browser")
		add(Item{Name: "Navegador", Group: "Básico", Found: okb, Detail: b,
			Hint: "sudo apt install firefox"})
	}

	// --- IA local ---
	if v, ok := look("nvidia-smi", "--query-gpu=name,driver_version", "--format=csv,noheader"); ok {
		add(Item{Name: "GPU NVIDIA (CUDA)", Group: "IA local", Found: true, Detail: v, Optional: true})
	} else {
		add(Item{Name: "GPU NVIDIA (CUDA)", Group: "IA local", Found: false, Optional: true,
			Detail: "nvidia-smi não encontrado", Hint: "driver NVIDIA + CUDA (para a Tesla P100)"})
	}
	if v, ok := look("vulkaninfo", "--summary"); ok {
		_ = v
		add(Item{Name: "Vulkan", Group: "IA local", Found: true, Detail: "disponível", Optional: true})
	} else {
		add(Item{Name: "Vulkan", Group: "IA local", Found: false, Optional: true,
			Detail: "vulkaninfo não encontrado", Hint: "sudo apt install mesa-vulkan-drivers vulkan-tools (para a RX 580)"})
	}
	srv, oksrv := firstFound("ollama", "llama-server", "llama-cli", "vllm", "lmstudio")
	add(Item{Name: "Servidor de modelo local", Group: "IA local", Found: oksrv, Detail: srv, Optional: true,
		Hint: "Ollama (ollama.com) ou llama.cpp"})

	// --- Robô de desktop (por SO) ---
	switch runtime.GOOS {
	case "linux":
		py, okpy := firstFound("python3", "python")
		add(Item{Name: "Python 3", Group: "Robô de desktop", Found: okpy, Detail: py,
			Hint: "sudo apt install python3 python3-pip"})
		_, okdog := probePython("dogtail")
		add(Item{Name: "dogtail", Group: "Robô de desktop", Found: okdog, Optional: true,
			Detail: pyDetail(okdog), Hint: "pip install dogtail"})
		_, okatspi := probePython("pyatspi")
		add(Item{Name: "AT-SPI (pyatspi)", Group: "Robô de desktop", Found: okatspi, Optional: true,
			Detail: pyDetail(okatspi), Hint: "sudo apt install python3-pyatspi at-spi2-core"})
	case "windows":
		py, okpy := firstFound("python", "python3", "py")
		add(Item{Name: "Python", Group: "Robô de desktop", Found: okpy, Detail: py,
			Hint: "instale o Python de python.org"})
		_, okpwa := probePython("pywinauto")
		add(Item{Name: "pywinauto", Group: "Robô de desktop", Found: okpwa, Optional: true,
			Detail: pyDetail(okpwa), Hint: "pip install pywinauto"})
	}

	// --- Robô de tela (web) ---
	node, oknode := have("node")
	add(Item{Name: "Node.js", Group: "Robô de tela (web)", Found: oknode, Detail: node, Optional: true,
		Hint: "sudo apt install nodejs npm"})
	_, okpw := firstFound("playwright")
	add(Item{Name: "Playwright", Group: "Robô de tela (web)", Found: okpw, Optional: true,
		Detail: cond(okpw, "instalado", "não encontrado"),
		Hint:   "npm install playwright && npx playwright install --with-deps chromium"})

	_, okms := firstFound("midscene")
	add(Item{Name: "Midscene (robô visual)", Group: "Robô de tela (web)", Found: okms, Optional: true,
		Detail: cond(okms, "instalado", "não encontrado (o Fábrica baixa pelo npx na 1ª vez, ~550 MB)"),
		Hint:   "npm install -g @midscene/cli@1.19.0 (Node.js 20.19+) e um modelo de visão nos Ajustes"})

	// --- Auditoria de segurança (Strix) ---
	_, okstrix := firstFound("strix")
	add(Item{Name: "Strix (auditoria de segurança)", Group: "Auditoria de segurança", Found: okstrix, Optional: true,
		Detail: cond(okstrix, "instalado", "não encontrado"),
		Hint:   "pipx install strix-agent (ou curl -sSL https://strix.ai/install | bash) e um modelo de IA nos Ajustes"})
	_, okdocker := firstFound("docker")
	add(Item{Name: "Docker (sandbox do Strix)", Group: "Auditoria de segurança", Found: okdocker, Optional: true,
		Detail: cond(okdocker, "instalado", "não encontrado"),
		Hint:   "docker.com (no Windows: Docker Desktop com WSL2); precisa estar rodando"})

	// --- Compilar (opcional, só quem builda) ---
	if v, ok := look("go", "version"); ok {
		add(Item{Name: "Go", Group: "Compilar (opcional)", Found: true, Detail: v, Optional: true})
	} else {
		add(Item{Name: "Go", Group: "Compilar (opcional)", Found: false, Optional: true,
			Detail: "não encontrado", Hint: "go.dev/dl (só é preciso para compilar do zero)"})
	}

	// --- Agentes externos (opcionais) ---
	for _, ag := range []struct{ name, bin string }{
		{"Claude Code", "claude"}, {"Codex", "codex"}, {"Gemini CLI", "gemini"},
		{"Qwen", "qwen"}, {"Aider", "aider"}, {"OpenCode", "opencode"},
	} {
		if p, ok := have(ag.bin); ok {
			add(Item{Name: ag.name, Group: "Agentes externos (opcionais)", Found: true, Detail: p, Optional: true})
		}
	}

	return r
}

// probePython checa se um módulo Python importa (dogtail, pyatspi, pywinauto).
func probePython(module string) (string, bool) {
	py, ok := firstFound("python3", "python", "py")
	if !ok {
		return "", false
	}
	ctx, cancel := context.WithTimeout(context.Background(), 6*time.Second)
	defer cancel()
	err := exec.CommandContext(ctx, py, "-c", "import "+module).Run()
	return module, err == nil
}

func pyDetail(ok bool) string {
	if ok {
		return "módulo disponível"
	}
	return "módulo não instalado"
}

func cond(b bool, yes, no string) string {
	if b {
		return yes
	}
	return no
}
