package engine

import (
	"fmt"
	"strings"

	"fabrica/internal/tasks"
)

// withContext junta ao pedido a conversa recente e as últimas tarefas DA MESMA
// CONVERSA, para que pedidos curtos como "faça uma por uma" ou "agora o outro"
// façam sentido sem misturar o que foi pedido numa conversa diferente.
func (e *Engine) withContext(conv, text string) string {
	var lines []string
	e.mu.Lock()
	log := append([]string(nil), e.history[conv]...)
	e.mu.Unlock()
	lines = append(lines, log...)
	recent := e.recentTasks(conv)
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

// recentTasks resume as últimas 4 tarefas encerradas dessa conversa (mais antiga primeiro).
func (e *Engine) recentTasks(conv string) []string {
	list := e.Tasks.ListConv(e.Project(), conv, e.Conv.Default(e.Project())) // mais novas primeiro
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

// remember guarda uma linha da conversa (as últimas 10 dela).
func (e *Engine) remember(conv, who, text string) {
	e.mu.Lock()
	defer e.mu.Unlock()
	h := append(e.history[conv], who+": "+clipStr(strings.TrimSpace(text), 600))
	if len(h) > 10 {
		h = h[len(h)-10:]
	}
	e.history[conv] = h
}

func clipStr(s string, n int) string {
	r := []rune(s)
	if len(r) <= n {
		return s
	}
	return string(r[:n]) + "…"
}
