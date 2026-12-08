"""Relatório da fila de tarefas (Markdown em <projeto>/.fabrica/relatorios/)."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import time

from app.core.ids import unique_id


@dataclass
class QueueEntry:
    goal: str
    status: str = "pendente"       # pendente | aplicado | proposto | sem alterações | falhou | cancelado
    summary: str = ""
    files: list[str] = field(default_factory=list)
    gates: str = ""
    seconds: float = 0.0


def write_report(project: Path, entries: list[QueueEntry], level: str) -> Path:
    folder = Path(project) / ".fabrica" / "relatorios"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{unique_id(folder, 'fila')}.md"
    ok = sum(e.status in ("aplicado", "proposto") for e in entries)
    lines = [f"# Fila de tarefas — {time.strftime('%d/%m/%Y %H:%M')}", "",
             f"Nível: **{level}** • {ok} de {len(entries)} tarefas com alterações", ""]
    for n, e in enumerate(entries, 1):
        lines += [f"## {n}. {e.goal}", f"- Resultado: **{e.status}** ({e.seconds:.0f} s)"]
        if e.summary:
            lines.append(f"- Resumo: {e.summary}")
        if e.files:
            lines.append("- Arquivos: " + ", ".join(e.files))
        if e.gates:
            lines.append(f"- Testes: {e.gates}")
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")
    return path
