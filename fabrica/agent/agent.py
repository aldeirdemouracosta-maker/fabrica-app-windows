"""
Agente de programação autônomo (estilo Codex).

Ciclo: a IA pede uma ferramenta -> o app executa (com permissão ou no modo
automático) -> devolve o resultado -> repete até a IA dar a resposta final.
Toda alteração de arquivo fica numa ChangeSet, desfeita por inteiro no Rollback.
"""

from __future__ import annotations

import os
import platform
import re
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from fabrica.agent.history import ChangeSet
from fabrica.agent.tools import READ_ONLY, Cancelled, ToolBox, truncate, validate
from fabrica.core.redaction import redact
from fabrica.core.usage import UsageLedger
from fabrica.providers.base import Provider, ProviderError

MAX_STEPS = 80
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
        "- Se faltar uma decisão que só o usuário pode tomar, pergunte e pare.\n"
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
        self._stop = threading.Event()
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
        changes = ChangeSet(self.root, summary=request[:300])
        result = RunResult(change_id=changes.id)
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
        problem = validate(call.name, call.args)
        if problem:
            return call.id, problem, True
        if call.name == "update_plan":
            self.cb.on_plan(call.args["steps"])
            return call.id, "Plano atualizado e exibido ao usuário.", False
        self.cb.on_tool(call.name, call.args)
        if call.name not in READ_ONLY and self.read_only:
            self.cb.on_tool_result(call.name, False, "Bloqueado: modo somente leitura.")
            return call.id, ("Bloqueado: o usuário escolheu o modo Somente leitura. Não altere arquivos "
                             "nem rode comandos; apenas analise e explique."), True
        if call.name not in READ_ONLY and not self.cb.approve(call.name, call.args):
            self.cb.on_tool_result(call.name, False, "Recusado pelo usuário.")
            return call.id, "O usuário recusou esta ação. Pergunte como ele prefere seguir.", True
        if self._stop.is_set():
            raise Cancelled()
        try:
            output, ok = self.tools.execute(changes, call.name, call.args), True
        except Cancelled:
            raise
        except Exception as e:
            output, ok = f"Erro: {e}", False
        output = truncate(output)
        self.cb.on_tool_result(call.name, ok, output)
        return call.id, self._outgoing(output), not ok

    def _outgoing(self, text: str) -> str:
        if not self.redact:
            return text
        masked, count = redact(text)
        if count:
            self.cb.on_notice(f"{count} segredo(s) mascarado(s) antes do envio.")
        return masked

    def _account(self, turn, result: RunResult):
        result.input_tokens += turn.input_tokens
        result.output_tokens += turn.output_tokens
        result.cost_usd += turn.cost_usd
        if self.ledger is not None and self.provider.is_cloud:
            self.ledger.record(self.provider.model, turn.input_tokens, turn.output_tokens, turn.cost_usd)
