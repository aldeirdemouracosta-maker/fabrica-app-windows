"""Checagem rápida depois de cada edição do agente (ideia do SWE-agent: o modelo vê o
erro de sintaxe na hora, sem esperar os testes).

- Python: compile() sempre; Ruff (se instalado) só com regras de erro grave
  (sintaxe, nomes indefinidos) — o mesmo conjunto que a CI do flake8 recomenda.
- JSON: json.loads.
Devolve uma lista de problemas legíveis (vazia = tudo certo).
"""
from __future__ import annotations

import difflib
import json
import shutil
import subprocess
import sys
from pathlib import Path

RUFF_FATAL = "E9,F63,F7,F82"


def tidy_edit(rel: str, before: str | None, after: str) -> tuple[str, list[str]]:
    """Correções automáticas seguras depois de uma edição (ideia do auto-lint do Aider),
    só nas linhas que o agente alterou — o resto do arquivo do usuário fica intacto:
    espaços no fim da linha, tabs na indentação de Python que usa espaços, quebra de
    linha final e o mesmo fim de linha (CRLF/LF) do arquivo original.

    Não remove imports "não usados": o modelo costuma pôr o import num passo e o uso
    no seguinte.
    """
    crlf = bool(before) and before.count("\r\n") == before.count("\n") > 0
    old_lines = (before or "").replace("\r\n", "\n").split("\n")
    new_lines = after.replace("\r\n", "\n").split("\n")
    changed = set()
    for tag, _i1, _i2, j1, j2 in difflib.SequenceMatcher(
            None, old_lines, new_lines, autojunk=False).get_opcodes():
        if tag != "equal":
            changed.update(range(j1, j2))
    is_py = Path(rel).suffix.lower() in (".py", ".pyw")
    keep_ws = Path(rel).suffix.lower() in (".md", ".markdown")  # "  " no fim = quebra de linha
    spaces_file = is_py and (before is None or not any(l.startswith("\t") for l in old_lines))
    counts = {"ws": 0, "tab": 0}
    for j in sorted(changed):
        line = new_lines[j]
        if spaces_file and line.startswith("\t"):
            body = line.lstrip(" \t")
            line = line[: len(line) - len(body)].expandtabs(4) + body
            counts["tab"] += 1
        stripped = line if keep_ws else line.rstrip(" \t")
        if stripped != line:
            counts["ws"] += 1
        new_lines[j] = stripped
    text = "\n".join(new_lines)
    notes = []
    if counts["ws"]:
        notes.append(f"espaços no fim de {counts['ws']} linha(s) removidos")
    if counts["tab"]:
        notes.append(f"tabs trocados por espaços na indentação de {counts['tab']} linha(s)")
    if text and not text.endswith("\n") and (before is None or before.endswith("\n")):
        text += "\n"
        notes.append("quebra de linha final adicionada")
    if crlf:
        text = text.replace("\n", "\r\n")
        if "\r\n" not in after or after.count("\r\n") != after.count("\n"):
            notes.append("fins de linha ajustados para CRLF como no arquivo original")
    return text, notes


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
    for name in ("ruff", "ruff.exe"):   # Linux/macOS e Windows (Scripts\\ruff.exe)
        local = Path(sys.executable).with_name(name)
        if local.exists():
            return str(local)
    return shutil.which("ruff")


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
