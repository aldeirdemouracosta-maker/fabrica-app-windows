"""Memória do projeto (ideia do CLAUDE.md/memória do Claude Code e do Aether Agent).

Fatos duradouros que o agente ou o usuário anotam ("os testes precisam de
DATABASE_URL", "a UI fica em app/ui") ficam em ``<projeto>/.fabrica/memoria.md`` e
entram no prompt das próximas sessões. É um arquivo do Fábrica, não do código do
projeto, por isso é gravado na hora (não passa pelo DIFF).
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

MEMORY_FILE = ".fabrica/memoria.md"
MAX_NOTE_CHARS = 300
MAX_MEMORY_CHARS = 3000
HEADER = "# Memória do projeto (Fábrica)\n\n"


def memory_path(root) -> Path:
    return Path(root) / MEMORY_FILE


def load_memory(root) -> str:
    p = memory_path(root)
    try:
        text = p.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    return text.removeprefix(HEADER).strip()[-MAX_MEMORY_CHARS:]


def add_note(root, note: str) -> str:
    """Anota um fato (uma linha, sem duplicar). Se passar do limite, as notas mais antigas
    saem primeiro. Devolve a nota gravada."""
    note = " ".join(str(note or "").split())[:MAX_NOTE_CHARS]
    if not note:
        raise ValueError("nota vazia")
    lines = [l for l in load_memory(root).splitlines() if l.strip()]
    if any(note.lower() in l.lower() for l in lines):
        return note
    lines.append(f"- {note} ({date.today().isoformat()})")
    while lines and len("\n".join(lines)) > MAX_MEMORY_CHARS:
        lines.pop(0)
    save_memory(root, "\n".join(lines))
    return note


def save_memory(root, text: str):
    p = memory_path(root)
    p.parent.mkdir(parents=True, exist_ok=True)
    text = text.strip()
    p.write_text(HEADER + text + "\n" if text else HEADER, encoding="utf-8")
