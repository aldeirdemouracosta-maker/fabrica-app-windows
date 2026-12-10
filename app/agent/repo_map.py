"""Mapa do repositório (ideia do Aider): as definições mais importantes do projeto num
resumo compacto, para o agente se orientar sem abrir arquivo por arquivo.

Extração de definições, do melhor para o mais simples:
1. tree-sitter (tree-sitter-language-pack), se a gramática estiver no cache local —
   o instalador baixa as principais; o Fábrica nunca baixa nada durante o uso;
2. ``ast`` do Python para arquivos .py;
3. expressões regulares para as demais linguagens.
Importância: quantas vezes o nome definido aparece em OUTROS arquivos.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from pathlib import Path
import ast
import os
import re

from app.history.checkpoints import SKIP_DIRS

LANG_BY_EXT = {
    ".py": "python", ".js": "javascript", ".jsx": "javascript", ".mjs": "javascript",
    ".ts": "typescript", ".tsx": "tsx", ".rs": "rust", ".go": "go", ".java": "java",
    ".c": "c", ".h": "c", ".cpp": "cpp", ".hpp": "cpp", ".cc": "cpp", ".cs": "csharp",
    ".rb": "ruby", ".php": "php", ".kt": "kotlin", ".swift": "swift",
}
DEF_NODE_TYPES = {
    "function_definition", "class_definition", "function_declaration", "class_declaration",
    "method_definition", "method_declaration", "function_item", "struct_item", "enum_item",
    "trait_item", "impl_item", "interface_declaration", "type_declaration", "type_spec",
    "enum_declaration", "struct_specifier", "class_specifier", "module", "constructor_declaration",
}
REGEX_DEF = re.compile(
    r"^[ \t]*(?:export\s+)?(?:pub(?:\(\w+\))?\s+)?(?:async\s+)?"
    r"(?:def|class|function|fn|func|struct|interface|enum|trait|impl|type)\s+([A-Za-z_]\w*)",
    re.M)
IDENT = re.compile(r"[A-Za-z_]\w{2,}")
MAX_FILES = 400
MAX_FILE_BYTES = 300_000


@dataclass
class Definition:
    name: str
    line: int
    signature: str


def _ts_parser(lang: str):
    """Parser tree-sitter só se já estiver no cache (nunca baixa durante o uso)."""
    try:
        import tree_sitter_language_pack as tslp
    except ImportError:
        return None
    try:
        cached = getattr(tslp, "downloaded_languages", None)
        if callable(cached) and lang not in set(cached()):
            return None
        return tslp.get_parser(lang)
    except Exception:
        return None


def _defs_tree_sitter(text: str, lang: str) -> list[Definition] | None:
    parser = _ts_parser(lang)
    if parser is None:
        return None
    src = text.encode("utf-8", errors="replace")
    tree = parser.parse(src)
    lines = text.splitlines()
    out, stack = [], [tree.root_node]
    while stack:
        node = stack.pop()
        if node.type in DEF_NODE_TYPES:
            name_node = node.child_by_field_name("name")
            if name_node is not None:
                row = node.start_point[0]
                out.append(Definition(src[name_node.start_byte:name_node.end_byte].decode(errors="replace"),
                                      row + 1, lines[row].strip()[:100] if row < len(lines) else ""))
        stack.extend(reversed(node.children))
    return sorted(out, key=lambda d: d.line)


def _defs_python(text: str) -> list[Definition] | None:
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return None
    lines = text.splitlines()
    out = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            out.append(Definition(node.name, node.lineno, lines[node.lineno - 1].strip()[:100]))
    return sorted(out, key=lambda d: d.line)


def _defs_regex(text: str) -> list[Definition]:
    out = []
    for m in REGEX_DEF.finditer(text):
        line = text.count("\n", 0, m.start()) + 1
        out.append(Definition(m.group(1), line, m.group(0).strip()[:100]))
    return out


def definitions(path: Path, text: str) -> list[Definition]:
    lang = LANG_BY_EXT.get(path.suffix.lower())
    if lang is None:
        return []
    found = _defs_tree_sitter(text, lang)
    if found is None and lang == "python":
        found = _defs_python(text)
    return found if found is not None else _defs_regex(text)


def build_repo_map(root: Path, max_chars: int = 4000) -> str:
    root = Path(root)
    files = []
    for base, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith("."))
        for n in sorted(names):
            p = Path(base) / n
            if p.suffix.lower() in LANG_BY_EXT and p.stat().st_size <= MAX_FILE_BYTES:
                files.append(p)
        if len(files) >= MAX_FILES:
            break
    if not files:
        return ""
    texts, defs, idents = {}, {}, {}
    for p in files[:MAX_FILES]:
        rel = p.relative_to(root).as_posix()
        try:
            texts[rel] = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        defs[rel] = definitions(p, texts[rel])
        idents[rel] = Counter(IDENT.findall(texts[rel]))
    total = Counter()
    for c in idents.values():
        total.update(c)
    defined_in = Counter(d.name for ds in defs.values() for d in {x.name: x for x in ds}.values())

    def weight(rel, name):
        """Usos do nome fora do arquivo, dividido por quantos arquivos o definem
        (nomes genéricos como close/json/__init__ valem pouco)."""
        if name.startswith("__") or len(name) < 3:
            return 0.0
        return (total[name] - idents[rel][name]) / max(1, defined_in[name])

    scored = []
    for rel, ds in defs.items():
        if not ds:
            continue
        top = sorted(ds, key=lambda d: -weight(rel, d.name))[:12]
        ranked = sorted(top, key=lambda d: d.line)  # mostra na ordem do arquivo
        score = sum(min(weight(rel, d.name), 50) for d in ds) + len(ds) * 0.1
        if rel.startswith(("tests/", "test/")) or "/tests/" in rel or Path(rel).name.startswith("test_"):
            score *= 0.2  # testes usam o código; o código principal importa mais
        scored.append((score, rel, ranked))
    scored.sort(key=lambda x: (-x[0], x[1]))

    out, used = [], 0
    for _score, rel, ranked in scored:
        block = [f"{rel}:"] + [f"  {d.line}: {d.signature}" for d in ranked]
        text = "\n".join(block) + "\n"
        if used + len(text) > max_chars:
            if not out:
                out.append(text[:max_chars])
            break
        out.append(text)
        used += len(text)
    return "".join(out)
