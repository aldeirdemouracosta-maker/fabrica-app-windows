"""
Estado da tela e do diálogo com a assistente.

    INÍCIO ──abrir/criar/importar──▶ PARADO ──pedido──▶ EXECUTANDO ──▶ RESULTADO
                                       ▲  │                               │
                                       │  └─ a IA pergunta "Deseja        │
                                       │     continuar?" ─▶ CONFIRMANDO ◀─┘
                                       └──────────── Não ─────────┘   Sim ─▶ EXECUTANDO

A tela pergunta ao estado o que mostrar: painéis de trabalho (só com projeto),
ações da assistente habilitadas, campo de mensagem liberado, botões Sim/Não.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

HOME, IDLE, CONFIRM, EXECUTING, FEEDBACK = "inicio", "parado", "confirmando", "executando", "resultado"

_CONFIRM = re.compile(r"(deseja|quer|posso|devo)\s+(continuar|prosseguir|seguir|que eu (?:continue|prossiga|siga|faça|aplique))"
                      r"[^?\n]*\?\s*$", re.I)
_STEPS_HEAD = re.compile(r"pr[óo]xim[oa]s?\s+passos?(?:\s+sugeridos?)?\s*:?\s*$", re.I)
_BULLET = re.compile(r"^\s*(?:[•\-*·]|\d+[.)])\s+(.+?)\s*$")


@dataclass
class AppState:
    state: str = HOME
    feedback_ok: bool = True
    next_steps: list[str] = field(default_factory=list)

    # ---------------------------------------------------------------- transições
    def open_project(self):
        self.state = IDLE
        self.next_steps = []

    def close_project(self):
        self.state = HOME
        self.next_steps = []

    def start(self) -> bool:
        """Um pedido começa a rodar (vindo de PARADO, RESULTADO ou de um Sim em CONFIRMANDO)."""
        if self.state in (IDLE, FEEDBACK, CONFIRM):
            self.state = EXECUTING
            self.next_steps = []
            return True
        return False

    def finish(self, ok: bool, final_text: str = ""):
        """Fim da execução: a resposta decide se é resultado ou pedido de confirmação."""
        if self.state != EXECUTING:
            return
        self.feedback_ok = ok
        self.next_steps = next_steps(final_text) if ok else []
        self.state = CONFIRM if ok and asks_confirmation(final_text) else FEEDBACK

    def cancel(self):
        if self.state == CONFIRM:
            self.state = IDLE
            self.next_steps = []

    # ---------------------------------------------------------------- o que a tela mostra
    @property
    def show_workspace(self) -> bool:
        return self.state != HOME

    @property
    def actions_enabled(self) -> bool:
        return self.state in (IDLE, FEEDBACK, CONFIRM)

    @property
    def input_enabled(self) -> bool:
        return self.state != EXECUTING

    @property
    def awaiting_confirmation(self) -> bool:
        return self.state == CONFIRM


def asks_confirmation(text: str) -> bool:
    """A resposta termina perguntando se pode continuar?"""
    last = [ln for ln in (text or "").strip().splitlines() if ln.strip()][-1:] or [""]
    return bool(_CONFIRM.search(last[0]))


def next_steps(text: str, limit: int = 3) -> list[str]:
    """Itens da lista 'Próximos passos sugeridos:' no fim da resposta (no máximo 3)."""
    lines = (text or "").splitlines()
    for i in range(len(lines) - 1, -1, -1):
        if _STEPS_HEAD.search(lines[i].strip().strip("*#").strip()):
            steps = []
            for ln in lines[i + 1:]:
                m = _BULLET.match(ln)
                if m:
                    steps.append(m.group(1).strip("*_ ").rstrip("."))
                elif ln.strip():
                    break
            return [s for s in steps if s][:limit]
    return []
