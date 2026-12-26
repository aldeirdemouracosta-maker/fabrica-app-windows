"""Cópia de trabalho virtual usada pelo agente.

O agente lê o projeto real, mas suas edições ficam só na memória
(``Overlay.changes``). Nada é gravado no projeto até o usuário aprovar o
diff final. Para rodar gates, ``materialize`` cria uma cópia temporária do
projeto com as edições aplicadas.
"""
from __future__ import annotations
from app.agent.rattle_policy import policy, unique_match

from pathlib import Path
import difflib
import hashlib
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
    i = unique_match(lines, key)
    if i is None:
        return None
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
        self.originals: dict[str, bytes | None] = {}

    def _baseline(self, rel):
        if rel not in self.originals:
            try:
                self.originals[rel] = (self.root / rel).read_bytes()
            except FileNotFoundError:
                self.originals[rel] = None
        return self.originals[rel]

    def original_hashes(self, changes):
        return {c.path: None if (data := self._baseline(c.path)) is None
                else hashlib.sha256(data).hexdigest() for c in changes}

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
            chunk = "".join(lines[start - 1:end])
            return f"[linhas {start}-{end} de {len(lines)}]\n" + chunk[:MAX_READ_CHARS]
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
        self._baseline(rel)
        self.changes[rel] = content
        return rel

    def append(self, path: str, new: str):
        """edit_file com "old" vazio: acrescenta no fim (modelos pequenos fazem isso para
        "adicionar uma função"). Separa com uma linha em branco; arquivo inexistente é criado."""
        rel = self._rel(path)
        if not (new or "").strip():
            raise AgentToolError("Informe 'new' com o texto a acrescentar.")
        data = self._baseline(rel)
        text = self.changes.get(rel, (data or b"").decode("utf-8", errors="replace"))
        if "\x00" in text[:4096]:
            raise AgentToolError(f"Arquivo binário: {rel}")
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
        if old and rel not in self.changes:
            data = self._baseline(rel)
            if data is None:
                raise AgentToolError(f"Arquivo não existe: {rel}")
            if b"\x00" in data[:4096]:
                raise AgentToolError(f"Arquivo binário: {rel}")
            text = data.decode("utf-8", errors="replace")
        else:
            text = self.changes.get(rel, "") if old else ""
        count = text.count(old) if old else 0
        result = policy(17, bool(old), min(count, 2))
        if result == 53:
            return self.append(rel, new)
        # Modelo pequeno costuma copiar a quebra de linha de "old" mas esquecer a de "new",
        # o que cola a linha seguinte na editada ("def f():    x = 1").
        if new and old.endswith("\n") and not new.endswith("\n"):
            new += "\n"
        if result == 54:
            raise AgentToolError(
                f"'old' aparece {count} vezes em {rel}. Inclua mais linhas para torná-lo único."
            )
        if result == 55:
            self.changes[rel] = text.replace(old, new or "", 1)
            return rel
        # Tolerância (ideia do Aider): modelos pequenos erram espaços e indentação.
        fixed = fuzzy_replace(text, old, new or "")
        if fixed is None:
            raise AgentToolError(
                f"'old' não encontrado em {rel}. Leia o arquivo de novo (read_file) e copie o trecho."
            )
        self.changes[rel] = fixed
        return rel

    # ----- resultado -----

    def diff(self) -> str:
        parts = []
        for rel in sorted(self.changes):
            data = self._baseline(rel)
            old = (data or b"").decode("utf-8", errors="replace")
            if data is None and not self.changes[rel]:
                parts.append(f"--- /dev/null\n+++ b/{rel} (novo arquivo vazio)\n")
                continue
            new = self.changes[rel]
            if old == new:
                continue
            parts.append("".join(line if line.endswith("\n") else line + "\n\\ Sem quebra de linha no fim do arquivo\n"
                                 for line in difflib.unified_diff(
                old.splitlines(True), new.splitlines(True),
                fromfile=f"a/{rel}", tofile=f"b/{rel}",
            )))
        return "\n".join(parts)

    def file_changes(self) -> list[FileChange]:
        out = []
        for rel in sorted(self.changes):
            data = self._baseline(rel)
            old = data.decode("utf-8", errors="replace") if data is not None else None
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
            target.write_bytes(content.encode("utf-8"))
        return dest
