"""
Estado salvo do projeto, para retomar de onde parou (mesmo depois de desligar o PC).

Fica em <projeto>/.fabrica/estado.json e guarda:
- a conversa com a IA (mensagens do provedor + transcrição exibida no chat);
- o plano atual e a fila de tarefas (o que já foi feito, o que falta);
- as últimas atividades.

Uma tarefa que estava "executando" quando o app fechou volta para "pendente":
ao retomar, a fila continua dela.
"""

from __future__ import annotations

import json
import os
import tempfile
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path

STATE_VERSION = 1
STATUSES = ("pendente", "executando", "concluida", "falhou", "interrompida")


@dataclass
class QueueTask:
    text: str
    status: str = "pendente"
    note: str = ""
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])
    finished_at: float | None = None


@dataclass
class ProjectState:
    saved_at: float = 0.0
    provider: str = ""            # anthropic | local | cloud (a conversa só volta no mesmo tipo)
    model: str = ""
    messages: list = field(default_factory=list)
    chat_html: str = ""
    plan: list = field(default_factory=list)
    queue: list[QueueTask] = field(default_factory=list)
    activity: list = field(default_factory=list)   # [(timestamp, status, texto)]
    version: int = STATE_VERSION

    def pending_tasks(self) -> list[QueueTask]:
        return [t for t in self.queue if t.status == "pendente"]

    def summary(self) -> str:
        when = time.strftime("%d/%m/%Y %H:%M", time.localtime(self.saved_at)) if self.saved_at else "?"
        done = sum(t.status == "concluida" for t in self.queue)
        turns = sum(1 for m in self.messages if isinstance(m, dict) and m.get("role") == "user"
                    and isinstance(m.get("content"), str))
        return (f"salvo em {when} • {turns} mensagem(ns) na conversa • fila: {done} concluída(s), "
                f"{len(self.pending_tasks())} pendente(s)")


def state_path(root: Path) -> Path:
    return Path(root) / ".fabrica" / "estado.json"


def save_state(root: Path, state: ProjectState) -> Path:
    state.saved_at = time.time()
    path = state_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = asdict(state)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".estado-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return path


def load_state(root: Path) -> ProjectState | None:
    path = state_path(root)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    queue = []
    for t in data.get("queue") or []:
        if isinstance(t, dict) and t.get("text"):
            task = QueueTask(str(t["text"]), t.get("status", "pendente"), t.get("note", ""),
                             t.get("id") or uuid.uuid4().hex[:8], t.get("finished_at"))
            if task.status not in STATUSES or task.status == "executando":
                task.status = "pendente"   # o app fechou no meio: refaz esta tarefa
            queue.append(task)
    return ProjectState(
        saved_at=float(data.get("saved_at") or 0),
        provider=str(data.get("provider") or ""),
        model=str(data.get("model") or ""),
        messages=[m for m in data.get("messages") or [] if isinstance(m, dict)],
        chat_html=str(data.get("chat_html") or ""),
        plan=[p for p in data.get("plan") or [] if isinstance(p, dict)],
        queue=queue,
        activity=[tuple(a) for a in data.get("activity") or [] if isinstance(a, list) and len(a) == 3],
    )


def delete_state(root: Path) -> None:
    state_path(root).unlink(missing_ok=True)


def resume_prompt(state: ProjectState) -> str:
    """Resumo para quando a conversa não pode voltar literalmente (trocou de IA)."""
    lines = ["Estamos retomando um trabalho neste projeto. Contexto salvo da sessão anterior:"]
    if state.plan:
        lines.append("Plano:")
        lines += [f"- [{p.get('status', 'pendente')}] {p.get('text', '')}" for p in state.plan]
    done = [t for t in state.queue if t.status == "concluida"]
    if done:
        lines.append("Tarefas já concluídas:")
        lines += [f"- {t.text[:200]}" for t in done[-10:]]
    asked = [m["content"] for m in state.messages
             if m.get("role") == "user" and isinstance(m.get("content"), str)]
    if asked:
        lines.append("Últimos pedidos do usuário:")
        lines += [f"- {a[:300]}" for a in asked[-5:]]
    return "\n".join(lines)
