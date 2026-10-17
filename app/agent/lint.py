"""Checagem rápida depois de cada edição do agente (ideia do SWE-agent: o modelo vê o
erro de sintaxe na hora, sem esperar os testes).

- Python: compile() sempre; Ruff (se instalado) só com regras de erro grave
  (sintaxe, nomes indefinidos) — o mesmo conjunto que a CI do flake8 recomenda.
- JSON: json.loads.
Devolve uma lista de problemas legíveis (vazia = tudo certo).
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

RUFF_FATAL = "E9,F63,F7,F82"


def quick_check(rel: str, content: str, project_root: Path | None = None) -> list[str]:
    suffix = Path(rel).suffix.lower()
    if suffix in (".py", ".pyw"):
        try:
            compile(content, rel, "exec")
        except SyntaxError as e:
            return [f"linha {e.lineno}: erro de sintaxe: {e.msg}"]
        return _ruff(rel, content, project_root)
    if suffix == ".json":
        try:
            json.loads(content)
        except json.JSONDecodeError as e:
            return [f"linha {e.lineno}: JSON inválido: {e.msg}"]
    return []


def _ruff_path() -> str | None:
    # O instalador põe o ruff no .venv do Fábrica, que não está no PATH quando o app
    # é aberto pelo menu; procura primeiro ao lado do Python em execução.
    local = Path(sys.executable).with_name("ruff")
    return str(local) if local.exists() else shutil.which("ruff")


def _ruff(rel: str, content: str, project_root: Path | None) -> list[str]:
    ruff = _ruff_path()
    if not ruff:
        return []
    try:
        cp = subprocess.run(
            [ruff, "check", "--select", RUFF_FATAL, "--output-format", "json",
             "--no-cache", "--stdin-filename", rel, "-"],
            input=content, capture_output=True, text=True, timeout=15,
            cwd=str(project_root) if project_root else None,
        )
        items = json.loads(cp.stdout or "[]")
    except (OSError, subprocess.SubprocessError, ValueError):
        return []
    out = []
    for it in items[:10]:
        loc = it.get("location") or {}
        out.append(f"linha {loc.get('row', '?')}: {it.get('code', '')} {it.get('message', '')}".strip())
    return out
