package engine

import (
	"bytes"
	"context"
	"fmt"
	"os"
	"strings"
	"time"

	"fabrica/internal/agent"
	"fabrica/internal/agents"
	"fabrica/internal/gates"
	"fabrica/internal/snapshot"
	"fabrica/internal/workspace"
)

// Agents lista os agentes externos conhecidos, marcando os instalados.
func (e *Engine) Agents() []agents.Agent { return agents.Detect() }

// withSettingsModel entrega ao agente externo o servidor de IA dos Ajustes
// (endereço, modelo e chave), para os agentes que não têm modelo próprio,
// como o mini-SWE-agent. Os demais agentes passam sem mudança.
func (e *Engine) withSettingsModel(ag agents.Agent) (agents.Agent, error) {
	if ag.ID != "miniswe" {
		return ag, nil
	}
	cfg := e.Config()
	model := cfg.Model
	if model == "" || model == "auto" {
		_, auto, err := e.ListModels(cfg.BaseURL, cfg.APIKey)
		if err != nil || auto == "" {
			return ag, fmt.Errorf("não consegui descobrir o modelo em %s; ligue o servidor de IA ou escolha o modelo nos Ajustes", cfg.BaseURL)
		}
		model = auto
	}
	key := cfg.APIKey
	if key == "" {
		key = "local" // servidores locais não pedem chave, mas a biblioteca exige um valor
	}
	ag.Vars = map[string]string{"base_url": cfg.BaseURL, "model": "openai/" + model}
	ag.Env = append(append([]string{}, ag.Env...), "OPENAI_API_KEY="+key)
	if cfg.IsLocal() {
		// o servidor local não deve passar por proxy de rede
		np := "127.0.0.1,localhost,::1"
		if cur := os.Getenv("NO_PROXY"); cur != "" {
			np = cur + "," + np
		}
		ag.Env = append(ag.Env, "NO_PROXY="+np, "no_proxy="+np)
	}
	return ag, nil
}

const externalNote = "\n\n(Você foi chamado pelo Fábrica. Trabalhe só nesta pasta e não faça commit no git: " +
	"o Fábrica roda os testes, mostra as mudanças e cuida do desfazer. Ao terminar, escreva um resumo curto, " +
	"em português, do que mudou e do que falta.)"

// runExternal faz a tarefa com um agente de terminal (Claude Code, Codex…).
// O disco volta ao estado de antes; as mudanças viram um Result igual ao do
// agente embutido, para seguirem o mesmo caminho (testes, revisar, aplicar).
func (e *Engine) runExternal(ctx context.Context, ag agents.Agent, ws *workspace.Workspace, goal string,
	readOnly bool, emit func(agent.Event)) agent.Result {
	snap, err := snapshot.Take(ws.Root)
	if err != nil {
		return agent.Result{Status: "error", Summary: err.Error()}
	}
	prompt := goal + externalNote
	if readOnly {
		prompt += "\nEsta tarefa é só de análise: não altere nenhum arquivo."
	}
	n := 0
	var thought string
	var steps []agent.Step
	step := func(s agent.Step, ok bool) {
		n++
		s.N, s.OK = n, ok
		steps = append(steps, s)
		emit(agent.Event{Kind: "step", Step: &s})
	}
	emit(agent.Event{Kind: "live", Text: ag.Name + " trabalhando…"})
	var logTail []string
	summary, runErr := agents.Run(ctx, ag, ws.Root, prompt, func(ev agents.Event) {
		switch ev.Kind {
		case "text":
			thought = ev.Text
			emit(agent.Event{Kind: "live", Text: "💭 " + clipStr(ev.Text, 300)})
		case "tool":
			step(agent.Step{Action: ev.Text, Target: ev.Target, Thought: clipStr(thought, 400)}, true)
			thought = ""
		case "log":
			logTail = append(logTail, ev.Text)
			if len(logTail) > 60 {
				logTail = logTail[1:]
			}
			emit(agent.Event{Kind: "live", Text: clipStr(ev.Text, 300)})
		}
	})
	if len(logTail) > 0 {
		step(agent.Step{Action: ag.Name, Target: "saída", Observation: strings.Join(logTail, "\n")}, runErr == nil)
	}
	changes := snap.Changes()
	if err := snap.Restore(changes); err != nil {
		return agent.Result{Status: "error", Steps: steps,
			Summary: "o agente mudou arquivos e não consegui desfazer todos: " + err.Error()}
	}
	status := "finished"
	switch {
	case ctx.Err() != nil:
		return agent.Result{Status: "cancelled", Summary: "cancelado", Steps: steps}
	case runErr != nil:
		status = "error"
		summary = strings.TrimSpace(summary + "\n" + runErr.Error())
	}
	if summary == "" {
		summary = ag.Name + " terminou sem resumo."
	}
	if readOnly {
		if len(changes) > 0 {
			summary += fmt.Sprintf("\n(o agente tentou mudar %d arquivo(s); desfiz, porque era só análise)", len(changes))
		}
		return agent.Result{Status: status, Summary: summary, Steps: steps}
	}
	res := agent.Result{Status: status, Summary: summary, Steps: steps}
	var pending []gates.Pending
	var diff strings.Builder
	for _, c := range changes {
		old, _ := snap.Before(c.Path)
		ch := agent.Change{Path: c.Path, Rel: c.Rel, Content: string(c.Content), Deleted: c.Deleted}
		if !c.New {
			o := string(old)
			ch.Old = &o
		}
		res.Changes = append(res.Changes, ch)
		pending = append(pending, gates.Pending{Rel: c.Rel, Content: ch.Content, Delete: c.Deleted})
		switch {
		case binary(old) || binary(c.Content):
			fmt.Fprintf(&diff, "--- %s\n(arquivo binário alterado)\n", c.Rel)
		case c.Deleted:
			diff.WriteString(agent.UnifiedDiff(c.Rel, string(old), ""))
		default:
			diff.WriteString(agent.UnifiedDiff(c.Rel, string(old), ch.Content))
		}
	}
	res.Diff = diff.String()
	if len(changes) > 0 && len(gates.Detect(ws.Root)) > 0 && ctx.Err() == nil {
		emit(agent.Event{Kind: "gates"})
		if rs, err := gates.Run(ctx, ws.Root, pending, 5*time.Minute, nil); err == nil && len(rs) > 0 {
			ok := gates.AllOK(rs)
			res.GatesGreen = &ok
			step(agent.Step{Action: "run_gates", Observation: gates.Summary(rs)}, ok)
			res.Steps = steps
		}
	}
	return res
}

func binary(b []byte) bool { return bytes.IndexByte(b, 0) >= 0 }
