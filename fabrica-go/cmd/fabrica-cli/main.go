// fabrica-cli: o Fábrica no terminal (Linux, Windows, WSL). Escreva o que quer;
// pedidos viram tarefas que o agente faz e testa sozinho.
package main

import (
	"bufio"
	"flag"
	"fmt"
	"os"
	"strconv"
	"strings"
	"sync"
	"time"

	"fabrica/internal/agent"
	"fabrica/internal/config"
	"fabrica/internal/engine"
	"fabrica/internal/gates"
	"fabrica/internal/tasks"
)

type term struct {
	mu      sync.Mutex
	confirm chan string
	inChat  bool
}

func (t *term) Emit(ev string, data any) {
	t.mu.Lock()
	defer t.mu.Unlock()
	switch ev {
	case "chat":
		if !t.inChat {
			fmt.Print("\nIA: ")
			t.inChat = true
		}
		fmt.Print(data)
	case "chat_done":
		if m, ok := data.(map[string]any); ok && m["error"] != nil {
			fmt.Printf("\n✖ %v", m["error"])
		}
		t.inChat = false
		fmt.Print("\n> ")
	case "task":
		tk := data.(tasks.Task)
		fmt.Printf("\n[%s] %s", tk.Status, tk.Goal)
		if tk.Summary != "" && tk.Status != tasks.Running {
			fmt.Printf(" — %s", tk.Summary)
		}
		if tk.Status == tasks.Applied {
			fmt.Printf("\n  arquivos: %s (testes %s). \"desfaz\" volta atrás.", strings.Join(tk.Files, ", "), tk.Gates)
		}
		if tk.Status == tasks.Review {
			fmt.Printf("\n%s\n  \"aplica\" grava, \"descarta\" joga fora.", tk.Diff)
		}
		fmt.Print("\n> ")
	case "step":
		m := data.(map[string]any)
		ev := m["event"].(agent.Event)
		switch ev.Kind {
		case "thinking":
			fmt.Printf("\r  … passo %d: pensando", ev.N)
		case "tokens":
			fmt.Printf("\r  … passo %d: gerando ~%s tokens", ev.N, ev.Text)
		case "step":
			mark := "✓"
			if !ev.Step.OK {
				mark = "✖"
			}
			fmt.Printf("\r  %s %d. %s %s\n", mark, ev.Step.N, ev.Step.Action, ev.Step.Target)
		}
	case "gates":
		rs := data.([]gates.Result)
		fmt.Print("\n" + gates.Summary(rs) + "> ")
	case "notice":
		fmt.Printf("\nℹ %v\n> ", data)
	}
}

func (t *term) Confirm(title, msg string) bool {
	ch := make(chan string, 1)
	t.mu.Lock()
	t.confirm = ch
	fmt.Printf("\n%s: %s [s/N] ", title, msg)
	t.mu.Unlock()
	ans := strings.ToLower(strings.TrimSpace(<-ch))
	return ans == "s" || ans == "sim" || ans == "y"
}

const help = `Escreva o que quer em português:
  "adicione validação de e-mail em cadastro.py"  → o agente faz, testa e aplica
  "corrija os testes" / "roda os testes" / "desfaz" / "aplica" / "descarta"
  "crie testes de tela" → testes dos botões/teclas (pygame, Qt, tkinter, site, .exe)
  "decompile a função main" (com o Ghidra + ReVa conectados)
  perguntas → conversa
Comandos: /abrir PASTA_ou_ZIP  /tarefas  /apagar N  /limpar  /parar  /status  /sair`

func main() {
	once := flag.String("p", "", "faz um pedido, espera terminar e sai")
	flag.Parse()
	ui := &term{}
	e := engine.New(config.Dir(), ui)
	defer e.Close()

	dir := flag.Arg(0)
	if dir == "" {
		dir = "."
	}
	if err := e.OpenProject(dir); err != nil {
		fmt.Println("✖", err)
		os.Exit(1)
	}
	if ok, msg := e.CheckAI(); ok {
		fmt.Println("✓", msg)
	} else {
		fmt.Println("⚠", msg)
	}
	fmt.Println("Projeto:", e.Project())

	if *once != "" {
		if _, err := e.Send(*once); err != nil {
			fmt.Println("✖", err)
			os.Exit(1)
		}
		time.Sleep(300 * time.Millisecond)
		for e.Status().Working || hasQueued(e) {
			time.Sleep(200 * time.Millisecond)
		}
		time.Sleep(200 * time.Millisecond)
		fmt.Println()
		return
	}

	fmt.Println(help)
	fmt.Print("> ")
	lines := make(chan string)
	go func() {
		sc := bufio.NewScanner(os.Stdin)
		for sc.Scan() {
			lines <- sc.Text()
		}
		close(lines)
	}()
	for line := range lines {
		ui.mu.Lock()
		if ui.confirm != nil {
			ch := ui.confirm
			ui.confirm = nil
			ui.mu.Unlock()
			ch <- line
			continue
		}
		ui.mu.Unlock()
		if !command(e, strings.TrimSpace(line)) {
			return
		}
	}
}

func hasQueued(e *engine.Engine) bool {
	for _, t := range e.Tasks.List(e.Project()) {
		if t.Status == tasks.Queued {
			return true
		}
	}
	return false
}

func command(e *engine.Engine, line string) bool {
	if line == "" {
		fmt.Print("> ")
		return true
	}
	cmd, arg, _ := strings.Cut(line, " ")
	switch cmd {
	case "/sair", "/exit", "/quit":
		return false
	case "/ajuda", "/help":
		fmt.Println(help)
	case "/abrir":
		if err := e.OpenProject(arg); err != nil {
			fmt.Println("✖", err)
		} else {
			fmt.Println("Projeto:", e.Project())
		}
	case "/tarefas":
		list := e.Tasks.List(e.Project())
		if len(list) == 0 {
			fmt.Println("Nenhuma tarefa.")
		}
		for i, t := range list {
			fmt.Printf("%2d. [%s] %s\n", i+1, t.Status, t.Goal)
		}
	case "/apagar":
		list := e.Tasks.List(e.Project())
		n, err := strconv.Atoi(arg)
		if err != nil || n < 1 || n > len(list) {
			fmt.Println("Use /apagar N (número da lista de /tarefas)")
		} else if err := e.DeleteTask(list[n-1].ID); err != nil {
			fmt.Println("✖", err)
		} else {
			fmt.Println("Apagada.")
		}
	case "/limpar":
		fmt.Printf("%d tarefa(s) encerrada(s) apagada(s).\n", e.ClearFinished())
	case "/parar":
		e.Cancel()
	case "/status":
		st := e.Status()
		fmt.Printf("Projeto: %s\nIA: %s\nNível: %s\n", st.Project, st.AI, st.Level)
		for _, m := range st.MCP {
			fmt.Printf("MCP %s: conectado=%v ferramentas=%d %s\n", m.Name, m.Connected, m.Tools, m.Error)
		}
		if st.Warning != "" {
			fmt.Println("⚠", st.Warning)
		}
	default:
		if _, err := e.Send(line); err != nil {
			fmt.Println("✖", err)
		}
		return true
	}
	fmt.Print("> ")
	return true
}
