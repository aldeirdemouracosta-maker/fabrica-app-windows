"""Cópia de trabalho virtual usada pelo agente.

O agente lê o projeto real, mas suas edições ficam só na memória
(``Overlay.changes``). Nada é gravado no projeto até o usuário aprovar o
diff final. Para rodar gates, ``materialize`` cria uma cópia temporária do
projeto com as edições aplicadas.
"""
from __future__ import annotations

from pathlib import Path
import difflib
import os
import re
import shutil
import subprocess
import tempfile

from app.agent.proposal import FileChange
from app.history.checkpoints import SKIP_DIRS

# Definição de topo (Python, JS/TS, Go, Rust, Java/C#-like simples): nome capturado no grupo 2.
DEF_RE = re.compile(
    r"^(?:async\s+)?(def|class|function|func|fn)\s+(?:\([^)]*\)\s*)?([A-Za-z_][A-Za-z0-9_]*)", re.M)

MAX_READ_CHARS = 12000
MAX_LIST = 300
MAX_SEARCH_HITS = 40
VENV_DIRS = (".venv", "venv")


def closest_block_hint(text: str, old: str, max_lines: int = 8) -> str:
    """Quando "old" não existe, mostra o trecho do arquivo mais parecido, com números de
    linha, para o modelo copiar de volta ou usar start_line/end_line."""
    want = [l.strip() for l in old.strip("\n").splitlines() if l.strip()][:max_lines]
    have = text.splitlines()
    if not want or not have:
        return ""
    n = len(want)
    key = "\n".join(want)
    best, best_i = 0.0, -1
    for i in range(max(1, len(have) - n + 1)):
        ratio = difflib.SequenceMatcher(None, key, "\n".join(l.strip() for l in have[i:i + n])).ratio()
        if ratio > best:
            best, best_i = ratio, i
    if best_i < 0 or best < 0.55:
        return ""
    block = "\n".join(f"{best_i + 1 + j}| {l}" for j, l in enumerate(have[best_i:best_i + n]))
    return (f"\nTrecho mais parecido (linhas {best_i + 1}-{best_i + n}):\n{block}\n"
            f'Copie exatamente esse texto em "old", ou use edit_file com start_line/end_line e "new".')


class AgentToolError(RuntimeError):
    """Erro devolvido ao modelo como observação (não interrompe a sessão)."""


def fuzzy_replace(text: str, old: str, new: str) -> str | None:
    """Troca ``old`` por ``new`` ignorando espaços no fim das linhas e diferença de
    indentação. Só aplica se houver exatamente uma posição compatível."""
    lines = text.splitlines(keepends=True)
    old_lines = [l.rstrip() for l in old.strip("\n").splitlines()]
    if not old_lines or not any(old_lines):
        return None
    key = [l.strip() for l in old_lines]
    n = len(key)
    matches = [i for i in range(len(lines) - n + 1)
               if [lines[i + j].strip() for j in range(n)] == key]
    if len(matches) != 1:
        return None
    i = matches[0]
    # Ajusta a indentação do trecho novo pela diferença encontrada na 1ª linha não vazia.
    first = next(j for j, l in enumerate(old_lines) if l.strip())
    file_indent = _indent(lines[i + first])
    old_indent = _indent(old_lines[first])
    new_lines = new.strip("\n").splitlines()
    adjusted = []
    for l in new_lines:
        if l.strip() and l.startswith(old_indent):
            l = file_indent + l[len(old_indent):]
        elif l.strip() and not old_indent:
            l = file_indent + l
        adjusted.append(l)
    newline = "\n" if lines[i + n - 1].endswith("\n") else ""
    replacement = "\n".join(adjusted) + newline if adjusted else ""
    return "".join(lines[:i]) + replacement + "".join(lines[i + n:])


def edited_snippet(before: str, after: str, context: int = 3, max_lines: int = 40) -> str:
    """Trecho alterado (já com a edição) e números de linha, como o Claude Code mostra
    depois de editar: o modelo confere na hora se sobrou ou faltou alguma linha."""
    old_lines, new_lines = before.splitlines(), after.splitlines()
    changed = [(j1, j2) for tag, _i1, _i2, j1, j2 in
               difflib.SequenceMatcher(None, old_lines, new_lines, autojunk=False).get_opcodes()
               if tag != "equal"]
    if not changed:
        return ""
    start = max(0, changed[0][0] - context)
    end = min(len(new_lines), max(changed[-1][1], changed[0][0] + 1) + context)
    cut = end - start > max_lines
    end = start + max_lines if cut else end
    width = len(str(end))
    body = "\n".join(f"{n:>{width}} | {new_lines[n - 1]}" for n in range(start + 1, end + 1))
    return (f"Trecho atual (linhas {start + 1}-{end}):\n{body}"
            + ("\n[... trecho maior; use read_file para ver o resto]" if cut else ""))


def _indent(line: str) -> str:
    return line[: len(line) - len(line.lstrip())].rstrip("\n")


class Overlay:
    def __init__(self, project_root: Path):
        self.root = Path(project_root).resolve()
        self.changes: dict[str, str] = {}

    # ----- caminhos -----

    def _rel(self, path: str) -> str:
        raw = (path or "").strip().replace("\\", "/").lstrip("/")
        if not raw:
            raise AgentToolError("Informe 'path' (caminho relativo ao projeto).")
        if len(raw.encode()) > 1024 or any(len(part.encode()) > 255 for part in raw.split("/")) \
                or "\x00" in raw:
            raise AgentToolError("Caminho inválido (nome longo demais ou com caracteres proibidos).")
        target = (self.root / raw).resolve()
        if target == self.root or self.root not in target.parents:
            raise AgentToolError(f"Caminho fora do projeto: {path}")
        rel = target.relative_to(self.root).as_posix()
        if any(part in SKIP_DIRS for part in Path(rel).parts):
            raise AgentToolError(f"Caminho em pasta ignorada/protegida: {path}")
        return rel

    def _disk_files(self):
        for base, dirs, files in os.walk(self.root):
            dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
            for name in sorted(files):
                yield (Path(base) / name).relative_to(self.root).as_posix()

    def exists(self, rel: str) -> bool:
        return rel in self.changes or (self.root / rel).is_file()

    # ----- ferramentas -----

    def read(self, path: str) -> str:
        rel = self._rel(path)
        if rel in self.changes:
            return self.changes[rel]
        p = self.root / rel
        if not p.is_file():
            raise AgentToolError(f"Arquivo não existe: {rel}")
        data = p.read_bytes()
        if b"\x00" in data[:4096]:
            raise AgentToolError(f"Arquivo binário: {rel}")
        return data.decode("utf-8", errors="replace")

    def read_for_model(self, path: str, start_line=None, end_line=None) -> str:
        """Arquivo inteiro (até MAX_READ_CHARS) ou só as linhas pedidas (economiza contexto)."""
        text = self.read(path)
        lines = text.splitlines(keepends=True)
        if start_line or end_line:
            try:
                start = max(1, int(start_line or 1))
                end = min(len(lines), int(end_line or start + 199))
            except (TypeError, ValueError):
                raise AgentToolError("start_line/end_line precisam ser números.")
            if start > len(lines):
                raise AgentToolError(f"O arquivo tem só {len(lines)} linhas.")
            chunk = "".join(f"{n}| {l}" if l.endswith("\n") else f"{n}| {l}\n"
                            for n, l in enumerate(lines[start - 1:end], start))
            return (f"[linhas {start}-{end} de {len(lines)}] (o prefixo 'N| ' é só a numeração, "
                    f"não faz parte do arquivo)\n" + chunk[:MAX_READ_CHARS])
        if len(text) > MAX_READ_CHARS:
            cut = text[:MAX_READ_CHARS]
            shown = cut.count("\n")
            return (cut + f"\n[... cortado: o arquivo tem {len(lines)} linhas; mostradas ~{shown}. "
                    f"Use read_file com start_line/end_line para ver o resto.]")
        return text

    def list_files(self, subdir: str = "") -> list[str]:
        prefix = ""
        if subdir and subdir.strip() not in (".", "/"):
            prefix = self._rel(subdir).rstrip("/") + "/"
        names = set(f for f in self._disk_files() if f.startswith(prefix))
        names |= {f for f in self.changes if f.startswith(prefix)}
        return sorted(names)

    def search(self, query: str) -> list[str]:
        q = (query or "").strip()
        if not q:
            raise AgentToolError("Informe 'query' (texto a procurar).")
        needle = q.lower()
        hits = [h for h in self._search_changed(needle)]
        if shutil.which("rg"):
            return (hits + self._search_rg(q))[:MAX_SEARCH_HITS]
        for rel in self.list_files():
            if rel in self.changes:
                continue
            try:
                text = self.read(rel)
            except AgentToolError:
                continue
            for n, line in enumerate(text.splitlines(), 1):
                if needle in line.lower():
                    hits.append(f"{rel}:{n}: {line.strip()[:200]}")
                    if len(hits) >= MAX_SEARCH_HITS:
                        return hits
        return hits

    def _search_changed(self, needle: str):
        for rel, text in sorted(self.changes.items()):
            for n, line in enumerate(text.splitlines(), 1):
                if needle in line.lower():
                    yield f"{rel}:{n}: {line.strip()[:200]}"

    def _search_rg(self, query: str) -> list[str]:
        """ripgrep: muito mais rápido em projetos grandes (usado se estiver instalado)."""
        cmd = [shutil.which("rg"), "-n", "-i", "-F", "--no-heading", "--max-count", "5",
               "--max-columns", "300"]
        for d in SKIP_DIRS:
            cmd += ["--glob", f"!{d}/"]
        cmd += ["--", query, "."]
        try:
            cp = subprocess.run(cmd, cwd=self.root, capture_output=True, text=True, timeout=30)
        except (OSError, subprocess.SubprocessError):
            return []
        out = []
        for line in cp.stdout.splitlines():
            rel, _, rest = line.removeprefix("./").partition(":")
            if rel in self.changes:
                continue
            num, _, text = rest.partition(":")
            out.append(f"{rel}:{num}: {text.strip()[:200]}")
            if len(out) >= MAX_SEARCH_HITS:
                break
        return out

    def write(self, path: str, content: str):
        rel = self._rel(path)
        if not isinstance(content, str):
            raise AgentToolError("'content' precisa ser texto.")
        self.changes[rel] = content
        return rel

    def append(self, path: str, new: str):
        """edit_file com "old" vazio: acrescenta no fim (modelos pequenos fazem isso para
        "adicionar uma função"). Separa com uma linha em branco; arquivo inexistente é criado."""
        rel = self._rel(path)
        if not (new or "").strip():
            raise AgentToolError("Informe 'new' com o texto a acrescentar.")
        text = self.read(rel) if self.exists(rel) else ""
        existing = {m.group(2) for m in DEF_RE.finditer(text)}
        repeated = sorted({m.group(2) for m in DEF_RE.finditer(new)} & existing)
        if repeated:
            raise AgentToolError(
                f"{rel} já define {', '.join(repeated)}. Acrescentar duplicaria o código: "
                'use edit_file com "old" (o trecho atual copiado do arquivo) e "new" (o corrigido).')
        if text.strip():
            text = text.rstrip("\n") + "\n\n"
        self.changes[rel] = text + new.strip("\n") + "\n"
        return rel

    def edit(self, path: str, old: str, new: str):
        rel = self._rel(path)
        if not old:
            return self.append(rel, new)
        text = self.read(rel)
        # Modelo pequeno costuma copiar a quebra de linha de "old" mas esquecer a de "new",
        # o que cola a linha seguinte na editada ("def f():    x = 1").
        if new and old.endswith("\n") and not new.endswith("\n"):
            new += "\n"
        count = text.count(old)
        if count > 1:
            raise AgentToolError(
                f"'old' aparece {count} vezes em {rel}. Inclua mais linhas para torná-lo único."
            )
        if count == 1:
            self.changes[rel] = text.replace(old, new or "", 1)
            return rel
        # Tolerância (ideia do Aider): modelos pequenos erram espaços e indentação.
        fixed = fuzzy_replace(text, old, new or "")
        if fixed is None:
            raise AgentToolError(
                f"'old' não encontrado em {rel}. Leia o arquivo de novo (read_file) e copie o trecho."
                + closest_block_hint(text, old)
            )
        self.changes[rel] = fixed
        return rel

    def edit_lines(self, path: str, start_line, end_line, new: str):
        """Troca as linhas start..end (1-based, inclusive) por ``new``. Alternativa a ``old``
        para modelos que não copiam o trecho exato; ``new`` vazio apaga as linhas."""
        rel = self._rel(path)
        text = self.read(rel)
        lines = text.splitlines(keepends=True)
        try:
            start = int(start_line)
            end = int(end_line if end_line not in (None, "") else start)
        except (TypeError, ValueError):
            raise AgentToolError("start_line/end_line precisam ser números.")
        if start < 1 or end < start or end > len(lines):
            raise AgentToolError(f"Faixa {start}-{end} inválida: {rel} tem {len(lines)} linhas.")
        replacement = new or ""
        if replacement and not replacement.endswith("\n"):
            replacement += "\n"
        self.changes[rel] = "".join(lines[:start - 1]) + replacement + "".join(lines[end:])
        return rel

    # ----- resultado -----

    def diff(self) -> str:
        parts = []
        for rel in sorted(self.changes):
            p = self.root / rel
            old = p.read_text(encoding="utf-8", errors="replace") if p.is_file() else ""
            new = self.changes[rel]
            if old == new:
                continue
            parts.append("".join(difflib.unified_diff(
                old.splitlines(True), new.splitlines(True),
                fromfile=f"a/{rel}", tofile=f"b/{rel}",
            )))
        return "\n".join(parts)

    def file_changes(self) -> list[FileChange]:
        out = []
        for rel in sorted(self.changes):
            p = self.root / rel
            old = p.read_text(encoding="utf-8", errors="replace") if p.is_file() else None
            if old != self.changes[rel]:
                out.append(FileChange(path=rel, content=self.changes[rel], reason="agente"))
        return out

    def materialize(self) -> Path:
        """Cópia temporária do projeto com as edições (para rodar gates).

        Venvs do projeto entram como link simbólico para que os gates usem o
        mesmo Python. Quem chama deve apagar a pasta (``shutil.rmtree``).
        """
        temp = Path(tempfile.mkdtemp(prefix="fabrica-agente-"))
        dest = temp / self.root.name
        shutil.copytree(self.root, dest, ignore=shutil.ignore_patterns(*SKIP_DIRS))
        for venv in VENV_DIRS:
            src = self.root / venv
            if src.is_dir():
                try:
                    (dest / venv).symlink_to(src, target_is_directory=True)
                except OSError:
                    pass
        for rel, content in self.changes.items():
            target = dest / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        return dest
