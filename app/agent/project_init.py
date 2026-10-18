"""/init (ideia do Claude Code e do Codex): a IA lê a estrutura do projeto e escreve um
AGENTS.md com o que um agente precisa saber — como rodar, testar e as convenções.
O arquivo passa pelo DIFF como qualquer outra alteração."""
from __future__ import annotations

from pathlib import Path
import os
import re

from app.agent.repo_map import build_repo_map
from app.history.checkpoints import SKIP_DIRS

TARGET = "AGENTS.md"
MANIFESTS = ("pyproject.toml", "requirements.txt", "setup.py", "setup.cfg", "package.json",
             "Cargo.toml", "go.mod", "pom.xml", "build.gradle", "CMakeLists.txt", "Makefile",
             "pytest.ini", "tox.ini", ".github/workflows/ci.yml")
MAX_FILES = 150


def _head(path: Path, limit: int) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")[:limit]
    except OSError:
        return ""


def _files(root: Path) -> list[str]:
    out = []
    for base, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith("."))
        out.extend((Path(base) / n).relative_to(root).as_posix() for n in sorted(names))
        if len(out) >= MAX_FILES:
            break
    return out[:MAX_FILES]


def init_prompt(root, stack: str = "") -> str:
    root = Path(root)
    parts = [
        "Escreva o arquivo AGENTS.md deste projeto, em português, para orientar agentes de IA "
        "(e pessoas) que vão trabalhar no código. Use só o que dá para confirmar pelas "
        "informações abaixo; se algo não estiver claro, escreva 'a confirmar' em vez de inventar.",
        "Seções, em Markdown e com no máximo 60 linhas no total:\n"
        "# AGENTS.md\n## Visão geral (2-3 frases)\n## Estrutura (pastas e arquivos principais)\n"
        "## Como instalar e rodar\n## Como testar (comandos exatos)\n"
        "## Convenções de código\n## Cuidados (o que não mexer, armadilhas)",
        "Responda SÓ com o conteúdo do arquivo, sem comentários antes ou depois.",
    ]
    if stack:
        parts.append(f"Tipo detectado: {stack}")
    existing = _head(root / TARGET, 4000)
    if existing:
        parts.append(f"AGENTS.md ATUAL (atualize e melhore, mantendo o que estiver certo):\n{existing}")
    readme = next((p for p in (root / "README.md", root / "README.rst", root / "README.txt",
                               root / "readme.md") if p.is_file()), None)
    if readme:
        parts.append(f"{readme.name} (início):\n{_head(readme, 2500)}")
    for name in MANIFESTS:
        text = _head(root / name, 1200)
        if text:
            parts.append(f"{name}:\n{text}")
    files = _files(root)
    parts.append(f"ARQUIVOS ({len(files)}{'+' if len(files) >= MAX_FILES else ''}):\n" + "\n".join(files))
    try:
        repo_map = build_repo_map(root, max_chars=3000)
    except Exception:
        repo_map = ""
    if repo_map:
        parts.append("MAPA DO CÓDIGO (principais definições):\n" + repo_map)
    return "\n\n".join(parts)


def clean_markdown(answer: str) -> str:
    """Tira <think>…</think> e cercas ```markdown que alguns modelos colocam em volta."""
    text = re.sub(r"<think>.*?</think>", "", answer or "", flags=re.S).strip()
    fence = re.match(r"^```[a-zA-Z]*\n(.*)\n```$", text, flags=re.S)
    if fence:
        text = fence.group(1).strip()
    return text + "\n" if text else ""
