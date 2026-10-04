"""@arquivo no pedido: anexa o conteúdo do arquivo (terminal e janela)."""

from __future__ import annotations

import re
from pathlib import Path

from fabrica.agent.history import HistoryError, resolve_inside

MENTION = re.compile(r"(?<![\w@])@([\w./\\-]+)")
MAX_CHARS = 20_000


def expand_mentions(root: Path, text: str) -> tuple[str, list[str]]:
    """Devolve o pedido com os arquivos citados anexados no fim, e a lista dos anexados."""
    attached, blocks = [], []
    for rel in dict.fromkeys(m.rstrip(".,;:!?") for m in MENTION.findall(text)):
        try:
            path = resolve_inside(root, rel)
        except (HistoryError, ValueError, OSError):
            continue
        if not path.is_file():
            continue
        try:
            body = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        if len(body) > MAX_CHARS:
            body = body[:MAX_CHARS] + f"\n... [cortado: {len(body) - MAX_CHARS} caracteres]"
        attached.append(rel)
        blocks.append(f"Arquivo {rel}:\n```\n{body}\n```")
    if not blocks:
        return text, []
    return text + "\n\n" + "\n\n".join(blocks), attached
