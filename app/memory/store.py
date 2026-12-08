"""Memória local por projeto (inspirada na ideia do claude-mem, reimplementada do zero).

- 100% local: arquivo JSONL em ``<projeto>/.fabrica/memory/notes.jsonl``.
- Sem rede, sem telemetria, sem segundo agente lendo a sessão.
- Segredos são removidos com ``redact_secrets`` antes de gravar.
- Recuperação por sobreposição de palavras + recência; sem embeddings.
"""
from __future__ import annotations
import json
import re
import time
from pathlib import Path

from app.privacy.redaction import redact_secrets

KINDS = ("decision", "finding", "note")
MAX_NOTE_CHARS = 500
MAX_NOTES = 500


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"\w+", text.lower()) if len(w) >= 4}


class ProjectMemory:
    def __init__(self, project_root: Path):
        self.file = Path(project_root) / ".fabrica" / "memory" / "notes.jsonl"

    def _load(self) -> list[dict]:
        if not self.file.is_file():
            return []
        notes = []
        for line in self.file.read_text(encoding="utf-8", errors="ignore").splitlines():
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(item, dict) and isinstance(item.get("text"), str):
                notes.append(item)
        return notes

    def add(self, kind: str, text: str) -> bool:
        """Grava uma nota. Retorna False se vazia ou duplicada."""
        kind = kind if kind in KINDS else "note"
        clean, _ = redact_secrets(" ".join(str(text).split()))
        clean = clean[:MAX_NOTE_CHARS]
        if not clean:
            return False
        notes = self._load()
        if any(n["text"] == clean for n in notes):
            return False
        notes.append({"ts": int(time.time()), "kind": kind, "text": clean})
        notes = notes[-MAX_NOTES:]
        self.file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.file.with_suffix(".tmp")
        tmp.write_text("".join(json.dumps(n, ensure_ascii=False) + "\n" for n in notes), encoding="utf-8")
        tmp.replace(self.file)
        return True

    def recall(self, request: str, limit: int = 5) -> list[dict]:
        req = _words(request)
        scored = []
        for i, n in enumerate(self._load()):
            overlap = len(req & _words(n["text"]))
            if overlap:
                scored.append((overlap, i, n))
        scored.sort(key=lambda t: (-t[0], -t[1]))
        return [n for _, _, n in scored[:limit]]

    def render(self, request: str, limit: int = 5) -> str:
        notes = self.recall(request, limit)
        if not notes:
            return ""
        lines = ["MEMÓRIA DO PROJETO (notas de sessões anteriores; podem estar desatualizadas):"]
        lines += [f"- [{n['kind']}] {n['text']}" for n in notes]
        return "\n".join(lines) + "\n"

    def clear(self) -> None:
        self.file.unlink(missing_ok=True)
