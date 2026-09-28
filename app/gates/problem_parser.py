from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
import re

@dataclass
class GateProblem:
    file: str
    line: int
    column: int
    message: str
    gate: str

PY_TRACE = re.compile(r'File "([^"]+)", line (\d+)')
GENERIC = re.compile(r'^(.*?\.(?:py|js|ts|tsx|jsx|rs|c|cpp|h|hpp|java|cs|go)):(\d+):(?:(\d+):)?\s*(.*)$')

def parse_problems(output: str, gate: str, project_root: Path):
    root = Path(project_root).resolve()
    problems = []
    lines = output.splitlines()
    for i, line in enumerate(lines):
        m = PY_TRACE.search(line)
        if m:
            problems.append(GateProblem(_normalize(m.group(1), root), int(m.group(2)), 1, lines[i+1].strip() if i+1 < len(lines) else "Erro Python", gate))
            continue
        m = GENERIC.match(line.strip())
        if m:
            problems.append(GateProblem(_normalize(m.group(1), root), int(m.group(2)), int(m.group(3) or 1), (m.group(4) or "Erro").strip(), gate))
    out, seen = [], set()
    for p in problems:
        k = (p.file, p.line, p.column, p.message, p.gate)
        if k not in seen:
            seen.add(k); out.append(p)
    return out

def _normalize(text: str, root: Path):
    p = Path(text)
    if p.is_absolute():
        try: return p.resolve().relative_to(root).as_posix()
        except Exception: return p.name
    return p.as_posix()
