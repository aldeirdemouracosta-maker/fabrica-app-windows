package engine

import (
	"fmt"
	"strings"

	"fabrica/internal/tasks"
)

// withContext junta ao pedido a conversa recente e as últimas tarefas, para que
// pedidos curtos como "faça uma por uma" ou "agora o outro" façam sentido.
func (e *Engine) withContext(text string) string {
	var lines []string
	e.mu.Lock()
	log := append([]string(nil), e.history...)
	e.mu.Unlock()
	lines = append(lines, log...)
	recent := e.recentTasks()
	if len(lines) == 0 && len(recent) == 0 {
		return text
	}
	var sb strings.Builder
	sb.WriteString("CONTEXTO (conversa e tarefas anteriores, para entender o pedido):\n")
	if len(recent) > 0 {
		sb.WriteString(strings.Join(recent, "\n") + "\n")
	}
	if len(lines) > 0 {
		sb.WriteString(strings.Join(lines, "\n") + "\n")
	}
	sb.WriteString("\nPEDIDO ATUAL: " + text)
	return sb.String()
}

// recentTasks resume as últimas 4 tarefas encerradas do projeto (mais antiga primeiro).
func (e *Engine) recentTasks() []string {
	list := e.Tasks.List(e.Project()) // mais novas primeiro
	var recent []string
	for i := 0; i < len(list) && len(recent) < 4; i++ {
		t := list[i]
		if t.Status == tasks.Queued || t.Status == tasks.Running {
			continue
		}
		s := fmt.Sprintf("- tarefa \"%s\": %s", clipStr(t.Goal, 160), t.Status)
		if t.Summary != "" {
			s += " — " + clipStr(t.Summary, 800)
		}
		if len(t.Files) > 0 {
			s += " (arquivos: " + strings.Join(t.Files, ", ") + ")"
		}
		recent = append([]string{s}, recent...)
	}
	return recent
}

// remember guarda uma linha da conversa (as últimas 10).
func (e *Engine) remember(who, text string) {
	e.mu.Lock()
	defer e.mu.Unlock()
	e.history = append(e.history, who+": "+clipStr(strings.TrimSpace(text), 600))
	if len(e.history) > 10 {
		e.history = e.history[len(e.history)-10:]
	}
}

func clipStr(s string, n int) string {
	r := []rune(s)
	if len(r) <= n {
		return s
	}
	return string(r[:n]) + "…"
}
