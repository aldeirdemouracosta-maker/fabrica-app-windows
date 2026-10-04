"""
Agente de programação autônomo (estilo Codex).

Ciclo: a IA pede uma ferramenta -> o app executa (com permissão ou no modo
automático) -> devolve o resultado -> repete até a IA dar a resposta final.
Toda alteração de arquivo fica numa ChangeSet, desfeita por inteiro no Rollback.
"""

from __future__ import annotations

import json
import os
import platform
import re
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from fabrica.agent.history import ChangeSet
from fabrica.core.state import ProjectState, resume_prompt
from fabrica.agent.tools import READ_ONLY, Cancelled, ToolBox, normalize_call, truncate, validate
from fabrica.core.redaction import redact
from fabrica.core.usage import UsageLedger
from fabrica.providers.base import Provider, ProviderError

MAX_STEPS = 80
# Modelos pequenos às vezes entram em ciclo pedindo a mesma ação. Na 3ª vez igual a ação é
# barrada (com aviso para a IA mudar de abordagem); depois de LOOP_STOP bloqueios a tarefa para.
REPEAT_BLOCK = 3
LOOP_STOP = 3
READ_ONLY_REASON = ("Bloqueado: o usuário escolheu o modo Somente leitura. Não altere arquivos nem rode comandos; "
                    "apenas analise e explique.")
COMPACT_REQUEST = (
    "Resuma a nossa conversa até aqui para continuarmos depois sem perder o fio. Em no máximo 15 linhas, "
    "em português: o objetivo do usuário, o que já foi feito (arquivos criados ou alterados e resultado dos "
    "testes), decisões tomadas e o que falta. Não use ferramentas; responda só com o resumo.")
NO_ANSWER = ("O usuário não pôde responder agora. Siga pela opção mais segura e diga no final qual escolheu, "
             "ou pare e explique o que precisa decidir.")
# Pedidos que exigem mexer em arquivos (para perceber quando a IA só "mostrou" o código).
_ACTION_REQUEST = re.compile(r"\b(cri[ae]r?|fa[cç]a|ger[ae]r?|adicion[ae]r?|implement[ae]r?|corrij[ae]|corrigir|"
                             r"escrev[ae]r?|mont[ae]r?|atualiz[ae]r?|refator[ae]r?|alter[ae]r?|mud[ae]r?|"
                             r"constru[ai]r?|edit[ae]r?|salv[ae]r?|ajust[ae]r?)\b", re.I)
_FILE_IN_TEXT = re.compile(r"\b[\w./-]+\.(py|js|mjs|ts|tsx|jsx|html|css|json|sh|md|java|go|rs|cs|php|rb|c|cpp|h|"
                           r"kt|toml|yaml|yml|txt)\b")
NUDGE = ("Você mostrou o código, mas não criou nem alterou nenhum arquivo. Use agora a ferramenta "
         "write_file (ou edit_file) para gravar cada arquivo, depois rode os testes com run_command e "
         "só então responda com o resultado real.")


def shows_code_instead_of_writing(request: str, answer: str) -> bool:
    """A IA respondeu com blocos de código e nomes de arquivo, mas o pedido era para fazer algo."""
    return bool(_ACTION_REQUEST.search(request or "") and "```" in (answer or "")
                and _FILE_IN_TEXT.search(answer or ""))
PROJECT_INSTRUCTION_FILES = ("AGENTS.md", "FABRICA.md", "CLAUDE.md")


DEFAULT_NAME = "Ada"


def _shell_hint() -> str:
    if os.name == "nt":
        return (f"Sistema: {platform.system()} {platform.release()}; comandos rodam no PowerShell.\n"
                "No PowerShell, evite 'python -c' com aspas dentro de aspas (elas se perdem): para ler ou "
                "procurar, use read_file e search; para lógica maior, crie um script com write_file e "
                "rode-o.\n\n")
    return (f"Sistema: {platform.system()} {platform.release()}; comandos rodam no bash. Use python3 "
            "(não 'python') se o projeto não tiver um ambiente virtual próprio.\n\n")


def system_prompt(project_root: Path, assistant_name: str = DEFAULT_NAME, confirm_first: bool = False) -> str:
    root = Path(project_root).resolve()
    name = (assistant_name or DEFAULT_NAME).strip()
    confirm = (
        "- Antes de uma tarefa que vai alterar arquivos ou rodar comandos em vários passos, investigue, "
        "mostre o plano em poucas linhas e termine a resposta com: \"Deseja continuar?\". Pare e espere "
        "a resposta. Perguntas, explicações e análises não precisam de confirmação.\n"
        if confirm_first else "")
    prompt = (
        f"Você é {name}, a assistente de programação do Fábrica App, trabalhando no computador do usuário "
        f"({platform.system()}). Responda sempre em português do Brasil, de forma clara e direta. Se perguntarem seu "
        f"nome, você é {name}.\n"
        f"Pasta do projeto: {root}\n"
        + _shell_hint() +
        "Como trabalhar:\n"
        "- Investigue o projeto com as ferramentas antes de alterar algo.\n"
        "- Para criar ou alterar arquivos use SEMPRE write_file ou edit_file, e rode os testes com "
        "run_command. Nunca apenas mostre o código na resposta esperando que o usuário copie.\n"
        "- Faça mudanças focadas no pedido e preserve o estilo do código existente.\n"
        "- Depois de alterar código, rode os testes ou o build e corrija o que falhar.\n"
        "- Nunca diga que algo funciona sem ter visto o resultado real de um comando.\n"
        "- Em tarefas com vários passos, publique o plano com update_plan e mantenha-o atualizado.\n"
        "- Se faltar uma decisão que só o usuário pode tomar, pergunte com ask_user (com opções curtas) "
        "em vez de adivinhar.\n"
        + confirm +
        "- Nunca invente resultados de testes, gates ou builds: só cite o que viu num comando real.\n\n"
        "Como responder ao terminar uma tarefa:\n"
        "Sucesso: \"✓ <tarefa> concluída.\" + o resultado concreto (ex.: 2 arquivos alterados, testes "
        "9/9 PASS).\n"
        "Erro: \"Não foi possível <tarefa>.\" + \"Motivo: <curto>\" + o que o usuário pode fazer.\n"
        "Termine com a seção \"Próximos passos sugeridos:\" e até 3 itens curtos começando com \"• \", "
        "escritos como pedidos que o usuário poderia te fazer (ex.: \"• Rodar os testes de novo\"). "
        "Eles viram botões na tela."
    )
    for name in PROJECT_INSTRUCTION_FILES:
        path = root / name
        if path.is_file():
            try:
                text = path.read_text(encoding="utf-8")[:20000]
            except OSError:
                continue
            prompt += f"\n\nInstruções do projeto ({name}):\n{text}"
            break
    return prompt


@dataclass
class Callbacks:
    on_text: Callable[[str], None] = lambda text: None
    on_tool: Callable[[str, dict], None] = lambda name, args: None
    on_tool_result: Callable[[str, bool, str], None] = lambda name, ok, output: None
    on_notice: Callable[[str], None] = lambda msg: None
    on_plan: Callable[[list], None] = lambda steps: None
    # (pergunta, opções) -> resposta do usuário ("" = sem resposta)
    ask: Callable[[str, list], str] = lambda question, options: ""
    # (nome da ferramenta, argumentos) -> True para permitir
    approve: Callable[[str, dict], bool] = lambda name, args: True


@dataclass
class RunResult:
    change_id: str | None = None
    changed_files: list[str] = field(default_factory=list)
    steps: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    final_text: str = ""
    last_input_tokens: int = 0   # tamanho da conversa na última volta (para saber se o contexto encheu)
    stopped: bool = False
    error: str | None = None


class Agent:
    def __init__(self, provider: Provider, project_root: Path, callbacks: Callbacks | None = None,
                 redact_secrets: bool = True, ledger: UsageLedger | None = None,
                 daily_budget_usd: float = 0.0):
        self.provider = provider
        self.root = Path(project_root).resolve()
        self.cb = callbacks or Callbacks()
        self.tools = ToolBox(self.root)
        # Só faz sentido mascarar o que vai para a nuvem.
        self.redact = redact_secrets and provider.is_cloud
        self.ledger = ledger
        self.daily_budget = daily_budget_usd
        self.read_only = False
        self.read_only_reason = READ_ONLY_REASON
        self.pending_context = ""     # resumo da conversa compactada, vai junto do próximo pedido
        self._stop = threading.Event()
        self._repeats: dict[str, int] = {}
        self._loop_blocks = 0
        if hasattr(provider, "notify"):
            provider.notify = lambda msg: self.cb.on_notice(msg)

    def stop(self):
        self._stop.set()
        self.tools.cancel()

    @property
    def stopping(self) -> bool:
        return self._stop.is_set()

    def run(self, request: str, images: list[dict] | None = None) -> RunResult:
        self._stop.clear()
        self.tools.reset()
        self._repeats.clear()
        self._loop_blocks = 0
        changes = ChangeSet(self.root, summary=request[:300])
        result = RunResult(change_id=changes.id)
        if self.pending_context:
            request = f"{self.pending_context}\n\nPedido atual:\n{request}"
            self.pending_context = ""
        history_start = self.provider.history_len()
        used_tools = False
        nudged = False
        if images:
            self.provider.add_user(self._outgoing(request), images)
        else:
            self.provider.add_user(self._outgoing(request))
        bad_json = 0

        try:
            while True:
                if result.steps >= MAX_STEPS:
                    self.cb.on_notice(f"Limite de {MAX_STEPS} etapas atingido. "
                                      "Envie 'continue' para prosseguir.")
                    break
                if self._stop.is_set():
                    raise Cancelled()
                if self.ledger is not None and self.provider.is_cloud:
                    self.ledger.ensure_within(self.daily_budget)

                result.steps += 1
                try:
                    turn = self.provider.run_turn(self.cb.on_text, lambda: self._stop.is_set())
                    bad_json = 0
                except ValueError:
                    bad_json += 1  # entrada de ferramenta ilegível: refaz a volta
                    if bad_json > 2:
                        raise ProviderError("A IA enviou dados inválidos repetidamente.")
                    continue

                if turn.stop == "cancelled":
                    raise Cancelled()
                self._account(turn, result)

                if turn.stop == "refusal":
                    self.cb.on_notice("O modelo recusou este pedido. Reformule e tente de novo.")
                    break
                if turn.stop == "pause":
                    continue
                if not turn.tool_calls:
                    if (not used_tools and not nudged and not self.read_only
                            and shows_code_instead_of_writing(request, turn.text)):
                        # Modelos locais pequenos às vezes "explicam" em vez de agir: pede uma vez.
                        nudged = True
                        self.cb.on_notice("A IA mostrou o código em vez de criar os arquivos; pedindo para "
                                          "ela gravar e testar.")
                        self.provider.add_user(NUDGE)
                        continue
                    result.final_text = turn.text
                    break
                used_tools = used_tools or any(c.name != "update_plan" for c in turn.tool_calls)
                if turn.stop == "max_tokens":
                    # Entrada cortada no meio: não executa, pede para dividir.
                    self.provider.add_tool_results([
                        (c.id, "Entrada cortada pelo limite de tamanho; não executada. "
                               "Divida em partes menores.", True) for c in turn.tool_calls
                    ])
                    continue

                self.provider.add_tool_results([self._run_tool(changes, c) for c in turn.tool_calls])
                if self._loop_blocks >= LOOP_STOP:
                    self.cb.on_notice("A IA ficou repetindo as mesmas ações sem avançar; tarefa parada. "
                                      "Reformule o pedido em passos menores ou troque de modelo (/ia).")
                    result.stopped = True
                    break
        except Cancelled:
            result.stopped = True
            self.provider.truncate_history(history_start)
            self.cb.on_notice("Agente interrompido.")
        except Exception as e:  # erro da API, orçamento, disco...
            self.provider.truncate_history(history_start)
            result.error = str(e)
        finally:
            result.changed_files = changes.changed_files
            if not result.changed_files:
                result.change_id = None
        return result

    # ------------------------------------------------------------------

    def _run_tool(self, changes: ChangeSet, call) -> tuple[str, str, bool]:
        name, args = normalize_call(call.name, call.args)
        problem = validate(name, args)
        if problem:
            return call.id, problem, True
        if name == "update_plan":
            self.cb.on_plan(args["steps"])
            return call.id, "Plano atualizado e exibido ao usuário.", False
        if name == "ask_user":
            raw = args.get("options") if isinstance(args.get("options"), list) else []
            options = [str(o) for o in raw if str(o).strip()][:6]
            answer = (self.cb.ask(args["question"], options) or "").strip()
            if self._stop.is_set():
                raise Cancelled()
            return call.id, (f"Resposta do usuário: {answer}" if answer else NO_ANSWER), False
        repeated = self._repeated(name, args)
        if repeated:
            self.cb.on_notice(f"A IA pediu a mesma ação pela {repeated}ª vez ({name}); barrada.")
            return call.id, (f"Você já fez exatamente esta chamada de {name} {repeated - 1} vezes e o resultado "
                             "não vai mudar. Não repita: use o resultado que já tem, tente outra abordagem "
                             "ou responda ao usuário explicando onde travou."), True
        self.cb.on_tool(name, args)
        if name not in READ_ONLY and self.read_only:
            self.cb.on_tool_result(name, False, "Bloqueado: modo somente leitura.")
            return call.id, self.read_only_reason, True
        if name not in READ_ONLY and not self.cb.approve(name, args):
            self.cb.on_tool_result(name, False, "Recusado pelo usuário.")
            return call.id, "O usuário recusou esta ação. Pergunte como ele prefere seguir.", True
        if self._stop.is_set():
            raise Cancelled()
        try:
            output, ok = self.tools.execute(changes, name, args), True
        except Cancelled:
            raise
        except Exception as e:
            output, ok = f"Erro: {e}", False
        if ok and name in ("write_file", "edit_file"):
            self._repeats.clear()  # o projeto mudou: reler ou rodar de novo é legítimo
        output = truncate(output)
        self.cb.on_tool_result(name, ok, output)
        return call.id, self._outgoing(output), not ok

    def has_history(self) -> bool:
        return bool(self.provider.export_messages())

    def compact(self, plan: list | None = None) -> bool:
        """
        Troca a conversa por um resumo feito pela própria IA (sem IA, se ela falhar), liberando o contexto.
        O resumo vai junto do próximo pedido. Devolve False se não havia conversa.
        """
        if not self.has_history():
            return False
        start = self.provider.history_len()
        summary = ""
        try:
            self.provider.add_user(COMPACT_REQUEST)
            turn = self.provider.run_turn(lambda t: None, self._stop.is_set)
            if not turn.tool_calls and turn.stop != "cancelled":
                summary = (turn.text or "").strip()
        except Exception:
            summary = ""
        self.provider.truncate_history(start)
        if not summary:
            summary = resume_prompt(ProjectState(messages=self.provider.export_messages(), plan=plan or []))
        steps = "".join(f"\n- [{p.get('status', 'pendente')}] {p.get('text', '')}" for p in plan or [])
        self.provider.truncate_history(0)
        self.pending_context = ("Resumo da conversa até aqui (compactada para liberar contexto):\n" + summary
                                + (f"\nPlano atual:{steps}" if steps else ""))
        return True

    def _repeated(self, name: str, args: dict) -> int:
        """Quantas vezes a mesma chamada já apareceu, se for para barrar; 0 se pode seguir."""
        key = name + json.dumps(args, sort_keys=True, ensure_ascii=False, default=str)
        count = self._repeats.get(key, 0) + 1
        self._repeats[key] = count
        if count < REPEAT_BLOCK:
            return 0
        self._loop_blocks += 1
        return count

    def _outgoing(self, text: str) -> str:
        if not self.redact:
            return text
        masked, count = redact(text)
        if count:
            self.cb.on_notice(f"{count} segredo(s) mascarado(s) antes do envio.")
        return masked

    def _account(self, turn, result: RunResult):
        result.input_tokens += turn.input_tokens
        if turn.input_tokens:
            result.last_input_tokens = turn.input_tokens
        result.output_tokens += turn.output_tokens
        result.cost_usd += turn.cost_usd
        if self.ledger is not None and self.provider.is_cloud:
            self.ledger.record(self.provider.model, turn.input_tokens, turn.output_tokens, turn.cost_usd)
