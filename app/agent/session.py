"""Agente com ferramentas: ciclo planejar → agir → observar (tipo Codex, IA local).

A cada passo o modelo responde UM objeto JSON (forçado por JSON schema)
escolhendo uma ação. O Fábrica executa a ação e devolve o resultado no
próximo prompt. Edições ficam no ``Overlay`` (memória) até o usuário aprovar
o diff final; o agente não roda comandos livres, só os gates do app.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import json
import re
import shutil
from typing import Callable

from app.agent.overlay import Overlay, AgentToolError, edited_snippet
from app.agent.lint import quick_check, tidy_edit
from app.agent.memory import add_note, load_memory
from app.agent.repo_map import build_repo_map
from app.agent.proposal import ProposalError, extract_json_object

ACTIONS = ("list_files", "read_file", "search", "edit_file", "write_file", "run_gates", "update_plan", "remember", "finish")

AGENT_SCHEMA = {
    "type": "object",
    "properties": {
        "thought": {"type": "string"},
        "action": {"type": "string", "enum": list(ACTIONS)},
        "path": {"type": "string"},
        "start_line": {"type": "integer"},
        "end_line": {"type": "integer"},
        "query": {"type": "string"},
        "old": {"type": "string"},
        "new": {"type": "string"},
        "content": {"type": "string"},
        "summary": {"type": "string"},
        "plan": {"type": "array", "items": {"type": "string"}},
        "note": {"type": "string"},
    },
    "required": ["thought", "action"],
}

INSTRUCTIONS = """Você é o agente de programação do Fábrica, trabalhando num projeto local.
Cumpra o OBJETIVO usando ferramentas, um passo por vez.

Responda SEMPRE com um único objeto JSON:
{"thought": "raciocínio curto", "action": "<ação>", ...campos da ação}

Ações:
- list_files  {"path": "pasta opcional"}            lista arquivos
- read_file   {"path": "arq"}                        lê um arquivo
              (arquivo grande: {"path": "arq", "start_line": 100, "end_line": 200})
- search      {"query": "texto"}                     procura texto no projeto
- edit_file   {"path": "arq", "old": "trecho exato", "new": "novo trecho"}
              troca UM trecho; copie "old" exatamente como está no arquivo.
              "old" deve conter TODAS as linhas a substituir: o que não estiver em
              "old" continua no arquivo.
              "old" vazio ("") acrescenta "new" no FIM do arquivo.
- edit_file   {"path": "arq", "start_line": 9, "end_line": 10, "new": "linhas novas"}
              troca as linhas 9 a 10 pelo texto "new" (sem "old"); use quando não conseguir
              copiar o trecho exato. read_file com start_line/end_line mostra os números.
- write_file  {"path": "arq", "content": "conteúdo completo"}   cria/substitui arquivo
- run_gates   {}                                     roda compilação/testes reais
- update_plan {"plan": ["[x] etapa feita", "[ ] próxima etapa"]}   plano/checklist
- remember    {"note": "fato curto"}                 guarda na memória do projeto um fato
              duradouro (como rodar, armadilha descoberta); não use para o andamento da tarefa
- finish      {"summary": "o que foi feito"}         encerra

Regras:
- Objetivo com 2 ou mais etapas: comece com update_plan e, ao concluir cada etapa,
  envie o plano de novo marcando-a com [x]. finish com etapas [ ] pendentes é recusado uma vez.
- Leia um arquivo (read_file) antes de editá-lo; edições sem leitura são recusadas. Prefira edit_file a write_file em arquivos existentes.
- Depois de cada edição você recebe uma checagem rápida (sintaxe/lint); corrija o que aparecer.
- Caminhos são relativos ao projeto. Não há acesso a rede nem a comandos de terminal.
- Suas edições só serão gravadas se o usuário aprovar o diff no final.
- Depois de alterar código, use run_gates para verificar. Nunca afirme que testes passaram sem rodar.
- Seja objetivo: não repita a mesma ação com os mesmos argumentos.
"""

GREEN_RULE = """
MODO "CORRIGIR ATÉ FICAR VERDE": o objetivo só está cumprido quando run_gates
não tiver nenhum FAIL/ERROR depois da sua última edição. finish antes disso é recusado.
"""

TEST_FILE_RE = re.compile(
    r"(^|/)(tests?|__tests__|spec)/|(^|/)test_[^/]*$|(^|/)[^/]*_test\.[a-z]+$|"
    r"(^|/)test\.[a-z]+$|\.(test|spec)\.[a-z]+$", re.I)

CHARS_PER_TOKEN = 3
INSTRUCTION_FILES = ("AGENTS.md", "CLAUDE.md", ".fabrica/instrucoes.md", "CONVENTIONS.md")
MAX_INSTRUCTION_CHARS = 4000


def load_project_instructions(root) -> str:
    """Regras do próprio projeto (AGENTS.md, CLAUDE.md, .fabrica/instrucoes.md...)."""
    from pathlib import Path
    parts, total = [], 0
    for name in INSTRUCTION_FILES:
        p = Path(root) / name
        if p.is_file():
            text = p.read_text(encoding="utf-8", errors="replace").strip()
            if text:
                chunk = f"[{name}]\n{text}"
                parts.append(chunk[: MAX_INSTRUCTION_CHARS - total])
                total += len(chunk)
                if total >= MAX_INSTRUCTION_CHARS:
                    break
    return "\n\n".join(parts)
MAX_BAD_REPLIES = 3
MAX_PLAN_ITEMS = 12
MAX_REPEATS = 3


@dataclass
class AgentStep:
    number: int
    thought: str
    action: str
    args: dict
    observation: str
    ok: bool = True

    def args_preview(self) -> str:
        shown = {}
        for k, v in self.args.items():
            v = str(v)
            shown[k] = v if len(v) <= 120 else v[:120] + f"… ({len(v)} caracteres)"
        return json.dumps(shown, ensure_ascii=False) if shown else ""


@dataclass
class AgentResult:
    status: str               # finished | max_steps | cancelled | error
    summary: str
    steps: list[AgentStep] = field(default_factory=list)
    diff: str = ""
    changes: list = field(default_factory=list)
    gates_green: bool | None = None


class AgentSession:
    def __init__(
        self,
        chat_fn: Callable[[str], str],
        overlay: Overlay,
        gates_fn: Callable[[Overlay], tuple[bool, str]] | None = None,
        context_tokens: int = 8192,
        max_tokens: int = 2048,
        max_steps: int = 25,
        green_mode: bool = False,
        on_event: Callable[[dict], None] | None = None,
        should_stop: Callable[[], bool] | None = None,
    ):
        self.chat_fn = chat_fn
        self.overlay = overlay
        self.gates_fn = gates_fn
        self.max_steps = max_steps
        self.green_mode = green_mode and gates_fn is not None
        self.on_event = on_event or (lambda e: None)
        self.should_stop = should_stop or (lambda: False)
        self.prompt_budget = max(4000, (context_tokens - max_tokens - 256) * CHARS_PER_TOKEN)
        self.steps: list[AgentStep] = []
        self.last_gates_green: bool | None = None
        self.project_instructions = load_project_instructions(overlay.root)
        self.memory = load_memory(overlay.root)
        self._base_files = None
        self._repo_map = None
        self.edited_since_gates = False
        self.read_paths: set[str] = set()
        self.plan: list[tuple[str, bool]] = []
        self._plan_warned = False
        self._compacted = 0
        self._rep_warned: set = set()
        self._last_gates_text: str | None = None

    # ----- ciclo principal -----

    def run(self, goal: str) -> AgentResult:
        self.goal = goal.strip()
        status, summary = "max_steps", f"Limite de {self.max_steps} passos atingido."
        bad_replies = 0

        if self.green_mode:
            self._record("Verificar o estado atual dos testes.", "run_gates", {}, *self._run_gates())

        for n in range(1, self.max_steps + 1):
            if self.should_stop():
                status, summary = "cancelled", "Cancelado pelo usuário."
                break
            self.on_event({"type": "thinking", "step": n})
            raw = self.chat_fn(self._build_prompt())
            if self.should_stop():
                status, summary = "cancelled", "Cancelado pelo usuário."
                break
            try:
                decision = self._parse(raw)
            except ProposalError as e:
                bad_replies += 1
                self._record("", "resposta_invalida", {}, f"Resposta recusada: {e}. Responda só o JSON.", ok=False)
                if bad_replies >= MAX_BAD_REPLIES:
                    status, summary = "error", "O modelo devolveu respostas inválidas repetidamente."
                    break
                continue
            bad_replies = 0

            action = decision["action"]
            args = {k: v for k, v in decision.items() if k not in ("thought", "action")}
            if self._is_repeating(action, args):
                key = (action, "" if action == "run_gates"
                       else json.dumps(args, sort_keys=True, default=str))
                if key not in self._rep_warned:
                    self._rep_warned.add(key)
                    self._record(decision.get("thought", ""), action, args,
                                 "Ação repetida sem progresso. Mude de estratégia: edite o arquivo, "
                                 "procure outro trecho ou rode run_gates.", ok=False)
                    continue
                self._record(decision.get("thought", ""), action, args,
                             "Ação repetida várias vezes sem progresso.", ok=False)
                status, summary = "error", "O agente entrou em repetição e foi interrompido."
                break

            if action == "finish":
                refusal = self._finish_refusal()
                if refusal:
                    self._record(decision.get("thought", ""), action, args, refusal, ok=False)
                    continue
                summary = str(args.get("summary") or "Concluído.")
                self._record(decision.get("thought", ""), action, args, "Sessão encerrada pelo agente.")
                status = "finished"
                break

            observation, ok = self._execute(action, args)
            self._record(decision.get("thought", ""), action, args, observation, ok=ok)

        return AgentResult(
            status=status,
            summary=summary,
            steps=self.steps,
            diff=self.overlay.diff(),
            changes=self.overlay.file_changes(),
            gates_green=self.last_gates_green,
        )

    # ----- ações -----

    def _execute(self, action: str, args: dict) -> tuple[str, bool]:
        try:
            if action == "list_files":
                files = self.overlay.list_files(str(args.get("path") or ""))
                if not files:
                    return "Nenhum arquivo.", True
                extra = f"\n[... mais {len(files) - 300} arquivos]" if len(files) > 300 else ""
                return "\n".join(files[:300]) + extra, True
            if action == "read_file":
                text = self.overlay.read_for_model(
                    str(args.get("path", "")), args.get("start_line"), args.get("end_line"))
                self.read_paths.add(self.overlay._rel(str(args.get("path", ""))))
                return text, True
            if action == "search":
                hits = self.overlay.search(str(args.get("query", "")))
                return "\n".join(hits) if hits else "Nenhuma ocorrência.", True
            if action in ("edit_file", "write_file"):
                path = str(args.get("path", ""))
                self._require_read(path)
                self._guard_tests(path)
                before = self.overlay.read(path) if self.overlay.exists(self.overlay._rel(path)) else None
                if action == "edit_file" and args.get("start_line") and not args.get("old"):
                    rel = self.overlay.edit_lines(path, args.get("start_line"), args.get("end_line"),
                                                  str(args.get("new", "")))
                    message = "Linhas trocadas (pendente de aprovação; os números de linha mudaram, releia)"
                elif action == "edit_file":
                    rel = self.overlay.edit(path, str(args.get("old", "")), str(args.get("new", "")))
                    message = "Editado (pendente de aprovação)"
                else:
                    rel = self.overlay.write(path, args.get("content", ""))
                    message = "Arquivo gravado (pendente de aprovação)"
                self.edited_since_gates = True
                tidied, notes = tidy_edit(rel, before, self.overlay.changes[rel])
                self.overlay.changes[rel] = tidied
                if notes:
                    message += " • ajustes automáticos: " + "; ".join(notes)
                snippet = "" if before is None else edited_snippet(before, tidied)
                return self._after_edit(rel, message, snippet)
            if action == "run_gates":
                return self._run_gates()
            if action == "update_plan":
                return self._update_plan(args.get("plan"))
            if action == "remember":
                try:
                    note = add_note(self.overlay.root, str(args.get("note", "")))
                except ValueError:
                    raise AgentToolError('Informe "note" com o fato a lembrar.')
                self.on_event({"type": "memory", "note": note})
                return f"Anotado na memória do projeto: {note}", True
        except AgentToolError as e:
            return f"ERRO: {e}", False
        except OSError as e:
            # Ex.: nome de arquivo longo demais ou inválido inventado pelo modelo.
            return f"ERRO: caminho inválido ({e.strerror or e.__class__.__name__}).", False
        return f"ERRO: ação desconhecida '{action}'.", False

    def _guard_tests(self, path: str):
        """No modo "corrigir até ficar verde" não se altera teste existente: ajustar a
        asserção ao bug daria um verde falso (regra 2 do produto)."""
        rel = self.overlay._rel(path)
        if self.green_mode and TEST_FILE_RE.search(rel) and (self.overlay.root / rel).is_file():
            raise AgentToolError(
                f"{rel} é um teste existente e não pode ser alterado neste modo. "
                "Corrija o código que o teste exercita, não o teste.")

    def _require_read(self, path: str):
        """Como no Claude Code: só edita arquivo existente depois de lê-lo nesta sessão
        (evita "old" inventado e edições que deixam a linha antiga no arquivo)."""
        rel = self.overlay._rel(path)
        if rel in self.overlay.changes or rel in self.read_paths or not self.overlay.exists(rel):
            return
        raise AgentToolError(f"Leia {rel} com read_file antes de alterá-lo.")

    def _after_edit(self, rel: str, message: str, snippet: str = "") -> tuple[str, bool]:
        problems = quick_check(rel, self.overlay.changes.get(rel, ""), self.overlay.root)
        tail = f"\n{snippet}" if snippet else ""
        if not problems:
            return f"{message}: {rel}. Checagem rápida: OK.{tail}", True
        return (f"{message}: {rel}.\n⚠ A checagem rápida encontrou problemas — corrija:\n- "
                + "\n- ".join(problems) + tail), False

    def _run_gates(self) -> tuple[str, bool]:
        if self.gates_fn is None:
            return "Gates indisponíveis nesta sessão.", False
        if self._last_gates_text is not None and not self.edited_since_gates:
            # Sem edição desde a última rodada o resultado seria idêntico: não gasta
            # tempo rodando de novo e empurra o modelo para editar (ou encerrar).
            hint = ("Nada foi editado desde o último run_gates; o resultado é o mesmo. "
                    + ("Os gates estão verdes: use finish." if self.last_gates_green
                       else "Edite o código com edit_file e rode run_gates de novo."))
            return f"{hint}\n\n{self._last_gates_text}", bool(self.last_gates_green)
        self.on_event({"type": "gates"})
        green, text = self.gates_fn(self.overlay)
        self.last_gates_green = green
        self._last_gates_text = text
        self.edited_since_gates = False
        return text, green

    def _update_plan(self, raw) -> tuple[str, bool]:
        """Checklist do agente (como a lista de tarefas do Claude Code / update_plan do Codex)."""
        if not isinstance(raw, list) or not raw:
            raise AgentToolError('Envie "plan" como lista: ["[x] etapa feita", "[ ] próxima"].')
        plan = []
        for item in raw[:MAX_PLAN_ITEMS]:
            text = str(item).strip()
            done = text[:3].lower() == "[x]" or text.startswith(("✓", "✔"))
            text = text[3:] if text[:3].lower() in ("[x]", "[ ]") else text.lstrip("✓✔ ")
            if text.strip():
                plan.append((text.strip()[:200], done))
        if not plan:
            raise AgentToolError("O plano está vazio.")
        self.plan = plan
        self.on_event({"type": "plan", "plan": list(plan)})
        done = sum(d for _, d in plan)
        return f"Plano atualizado ({done}/{len(plan)} concluídas):\n{self._render_plan()}", True

    def _render_plan(self) -> str:
        return "\n".join(f"[{'x' if d else ' '}] {t}" for t, d in self.plan)

    def _finish_refusal(self) -> str:
        pending = [t for t, d in self.plan if not d]
        if pending and not self._plan_warned:
            self._plan_warned = True
            return ("Recusado: o plano ainda tem etapas pendentes: " + "; ".join(pending)
                    + ". Conclua-as, ou envie update_plan marcando [x] o que já foi feito.")
        if not self.green_mode:
            return ""
        if self.edited_since_gates:
            return "Recusado: houve edições depois do último run_gates. Rode run_gates antes de finish."
        if not self.last_gates_green:
            return "Recusado: os gates ainda têm FAIL/ERROR. Corrija e rode run_gates."
        return ""

    # ----- prompt e histórico -----

    def _record(self, thought, action, args, observation, ok=True):
        step = AgentStep(len(self.steps) + 1, thought or "", action, args, observation, ok)
        self.steps.append(step)
        self.on_event({"type": "step", "step": step})

    def _is_repeating(self, action: str, args: dict) -> bool:
        if action == "finish":
            return False
        same = 0
        for s in reversed(self.steps):
            # run_gates ignora argumentos: modelos que preenchem campos inventados
            # ("summary", "note"...) a cada chamada não devem escapar da detecção.
            if s.action == action and (action == "run_gates" or s.args == args):
                same += 1
            else:
                break
        return same >= MAX_REPEATS - 1

    def _parse(self, raw: str) -> dict:
        data = extract_json_object(raw)
        action = str(data.get("action", "")).strip()
        if action not in ACTIONS:
            raise ProposalError(f"ação inválida '{action}'; use uma de {', '.join(ACTIONS)}")
        data["action"] = action
        return data

    def _build_prompt(self) -> str:
        header = INSTRUCTIONS + (GREEN_RULE if self.green_mode else "")
        if self.project_instructions:
            header += f"\nINSTRUÇÕES DO PROJETO (siga-as):\n{self.project_instructions}\n"
        if self.memory:
            header += f"\nMEMÓRIA DO PROJETO (aprendido em sessões anteriores):\n{self.memory}\n"
        header += f"\nOBJETIVO:\n{self.goal}\n"
        if self.plan:
            header += f"\nPLANO ATUAL:\n{self._render_plan()}\n"
        if self._base_files is None:
            self._base_files = self.overlay.list_files()  # lista o disco uma vez por sessão
        files = sorted(set(self._base_files) | set(self.overlay.changes))
        header += f"\nARQUIVOS DO PROJETO ({len(files)}):\n" + "\n".join(files[:150])
        if len(files) > 150:
            header += f"\n[... mais {len(files) - 150}]"
        if self._repo_map is None:
            try:
                self._repo_map = build_repo_map(self.overlay.root, max_chars=min(4000, self.prompt_budget // 6))
            except Exception:
                self._repo_map = ""
        if self._repo_map:
            header += "\n\nMAPA DO CÓDIGO (principais definições, linha: assinatura):\n" + self._repo_map
        header += "\n\nHISTÓRICO:\n"
        footer = "\n\nResponda agora com o JSON do próximo passo."

        budget = self.prompt_budget - len(header) - len(footer)
        recent, older = self._fit_recent(budget)
        if older:
            # Não cabe tudo: os passos antigos viram um resumo compacto (como o
            # auto-compact do Claude Code, mas sem gastar uma chamada extra à IA).
            reserve = min(2500, budget // 4)
            recent, older = self._fit_recent(budget - reserve)
            if not recent and self.steps:   # sempre mostra ao menos o último passo
                recent, older = [self._render_step(self.steps[-1], 0)[:budget - reserve]], self.steps[:-1]
            history = "".join(recent)
            if older:
                digest = self._digest(older)[:reserve]
                if len(older) != self._compacted:
                    self._compacted = len(older)
                    self.on_event({"type": "compacted", "steps": len(older)})
                history = (f"RESUMO DOS PASSOS 1-{older[-1].number} (compactados para caber no contexto):\n"
                           f"{digest}\n\n" + history)
        else:
            history = "".join(recent) if recent else "(nenhum passo ainda)\n"
        return header + history + footer

    def _render_step(self, step: AgentStep, age: int) -> str:
        cap = 6000 if age < 2 else 1500
        obs = step.observation
        if len(obs) > cap:
            obs = obs[:cap] + f"\n[... resultado cortado, {len(step.observation)} caracteres]"
        return (f"### Passo {step.number}\nPensamento: {step.thought}\n"
                f"Ação: {step.action} {step.args_preview()}\nResultado:\n{obs}\n")

    def _fit_recent(self, budget: int) -> tuple[list[str], list[AgentStep]]:
        """Passos mais recentes completos que cabem no orçamento; devolve também os que sobraram."""
        rendered: list[str] = []
        for age, step in enumerate(reversed(self.steps)):
            full = self._render_step(step, age)
            if len(full) >= budget:
                return list(reversed(rendered)), self.steps[: len(self.steps) - age]
            rendered.append(full)
            budget -= len(full)
        return list(reversed(rendered)), []

    def _digest(self, steps: list[AgentStep]) -> str:
        """Fatos dos passos antigos: o que já foi lido, buscado, alterado e o que falhou."""
        reads, searches, edited, errors = [], [], [], []
        last_gates = ""
        for st in steps:
            path = str(st.args.get("path", ""))
            if st.action == "read_file" and st.ok:
                where = path
                if st.args.get("start_line") or st.args.get("end_line"):
                    where += f" (linhas {st.args.get('start_line', 1)}-{st.args.get('end_line', '')})"
                if where not in reads:
                    reads.append(where)
            elif st.action == "search" and st.ok:
                searches.append(f'"{st.args.get("query", "")}"')
            elif st.action in ("edit_file", "write_file") and st.ok and path not in edited:
                edited.append(path)
            elif st.action == "run_gates":
                last_gates = f"passo {st.number}: {st.observation.splitlines()[0] if st.observation else ''}"
            if not st.ok and st.action != "run_gates":
                first = st.observation.splitlines()[0] if st.observation else ""
                errors.append(f"passo {st.number} {st.action} {path}: {first[:150]}".replace("  ", " "))
        lines = []
        if reads:
            lines.append("- Arquivos já lidos: " + ", ".join(reads[-20:]))
        if searches:
            lines.append("- Buscas feitas: " + ", ".join(searches[-10:]))
        if edited:
            lines.append("- Arquivos editados nesses passos: " + ", ".join(edited))
        if last_gates:
            lines.append("- Último run_gates resumido: " + last_gates)
        if errors:
            lines.append("- Tentativas que falharam (não repita igual):\n  " + "\n  ".join(errors[-6:]))
        pending = sorted(self.overlay.changes)
        if pending:
            lines.append("- Arquivos com edições pendentes agora: " + ", ".join(pending))
        lines.append("- Para ver o conteúdo atual de um arquivo, use read_file de novo.")
        return "\n".join(lines)


def gates_on_overlay(stack: str, timeout_s: int = 90):
    """Cria a função de gates do agente: roda os gates numa cópia com as edições."""
    from app.gates.runner import GateRunner, summarize_results

    def run(overlay: Overlay) -> tuple[bool, str]:
        temp_project = overlay.materialize()
        try:
            results = GateRunner(timeout_s=timeout_s).run_all(temp_project, stack)
        finally:
            shutil.rmtree(temp_project.parent, ignore_errors=True)
        summary = summarize_results(results)
        green = summary.get("FAIL", 0) == 0 and summary.get("ERROR", 0) == 0
        lines = [f"Gates: {summary.get('PASS', 0)} PASS, {summary.get('FAIL', 0)} FAIL, "
                 f"{summary.get('ERROR', 0)} ERROR, {summary.get('SKIP', 0)} SKIP"]
        for r in results:
            lines.append(f"- {r.name}: {r.status}")
        for r in results:
            if r.status in ("FAIL", "ERROR") and r.output:
                lines.append(f"\n--- saída de {r.name} (final) ---\n{r.output[-2500:]}")
        return green, "\n".join(lines)

    return run
