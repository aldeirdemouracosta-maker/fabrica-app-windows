"""
Pendências do projeto: tudo o que falta para ele ficar completo, num só lugar.
- arquivos referenciados que não existem (ex.: <script src="support.js"> sem o arquivo);
- marcadores TODO / FIXME / XXX deixados no código;
- itens de Conclusão em Atenção/Pendente, verificações que falharam e problemas encontrados.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

from fabrica.core.workspace import EXPORT_SKIP

REF_EXT = {".html", ".htm", ".css", ".js", ".mjs", ".jsx", ".tsx", ".ts", ".json"}
_REF_PATTERNS = [
    re.compile(r"""(?:src|href)\s*=\s*["']([^"'#?]+)["']""", re.I),
    re.compile(r"""url\(\s*["']?([^"')#?]+)["']?\s*\)""", re.I),
    re.compile(r"""(?:import\s[^'"]*from\s*|import\s*\(\s*|require\s*\(\s*)["'](\.{1,2}/[^"']+)["']"""),
]
_TODO = re.compile(r"(?:#|//|/\*|<!--|\*)\s*(TODO|FIXME|XXX|HACK)\b[:\s]*(.*)", re.I)
TODO_EXT = {".py", ".js", ".mjs", ".ts", ".tsx", ".jsx", ".html", ".htm", ".css", ".cs", ".java", ".go", ".rs",
            ".php", ".rb", ".kt", ".c", ".cpp", ".h"}


@dataclass
class Pending:
    kind: str          # Arquivo ausente | TODO | Verificação | Conclusão | Problema
    title: str
    path: str = ""
    line: int = 0
    fix_prompt: str = ""


def _is_local(ref: str) -> bool:
    ref = ref.strip()
    return bool(ref) and not re.match(r"^(?:[a-z][a-z0-9+.-]*:|//|data:|\{|\$|<)", ref, re.I)


def scan_files(root: Path, limit: int = 200) -> list[Pending]:
    root = Path(root)
    out: list[Pending] = []
    seen_missing = set()
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in EXPORT_SKIP)
        for fname in sorted(filenames):
            path = Path(dirpath) / fname
            ext = path.suffix.lower()
            if ext not in REF_EXT and ext not in TODO_EXT:
                continue
            try:
                if path.stat().st_size > 1024 * 1024:
                    continue
                text = path.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            rel = path.relative_to(root).as_posix()
            for i, line in enumerate(text.splitlines(), 1):
                if ext in REF_EXT:
                    for rx in _REF_PATTERNS:
                        for m in rx.finditer(line):
                            ref = m.group(1).strip()
                            if not _is_local(ref):
                                continue
                            target = (root / ref.lstrip("/")) if ref.startswith("/") else (path.parent / ref)
                            candidates = [target]
                            if not target.suffix:  # import './util' → util.js / util.ts / index.js
                                candidates += [target.with_suffix(s) for s in (".js", ".ts", ".jsx", ".tsx", ".mjs")]
                                candidates += [target / "index.js", target / "index.ts"]
                            if any(c.exists() for c in candidates):
                                continue
                            key = (rel, ref)
                            if key in seen_missing:
                                continue
                            seen_missing.add(key)
                            out.append(Pending(
                                "Arquivo ausente", f"{rel} usa '{ref}', que não existe no projeto", rel, i,
                                f"O arquivo {rel} (linha {i}) referencia '{ref}', que não existe no projeto. "
                                "Descubra o que esse arquivo deveria conter e crie-o, ou corrija a referência."))
                if ext in TODO_EXT:
                    t = _TODO.search(line)
                    if t:
                        note = t.group(2).strip().rstrip("*/-> ").strip() or "(sem descrição)"
                        out.append(Pending("TODO", f"{t.group(1).upper()}: {note[:120]}", rel, i,
                                           f"Resolva o {t.group(1).upper()} em {rel}, linha {i}: {note}"))
                if len(out) >= limit:
                    return _ordered(out)
    return _ordered(out)


def _ordered(items: list[Pending]) -> list[Pending]:
    """Arquivos ausentes primeiro (quebram o app), depois TODOs; mesma ordem em qualquer sistema."""
    return sorted(items, key=lambda p: (p.kind != "Arquivo ausente", p.path, p.line))
