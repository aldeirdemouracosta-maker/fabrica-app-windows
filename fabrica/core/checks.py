"""
Verificações reais do projeto ("Gates"): compilação, testes, build e busca de segredos.
Os comandos são escolhidos pelo app conforme o tipo de projeto — nunca pela IA —
e o resultado é o código de saída real (nada de PASS inventado).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path

from fabrica.core.redaction import redact
from fabrica.core.workspace import EXPORT_SKIP

TEXT_EXT = {".py", ".js", ".ts", ".tsx", ".jsx", ".json", ".env", ".yml", ".yaml", ".toml", ".ini",
            ".cfg", ".cs", ".java", ".kt", ".go", ".rs", ".php", ".rb", ".sh", ".ps1", ".txt", ".xml",
            ".properties", ".config"}


@dataclass
class Check:
    name: str
    command: str | None       # None = verificação interna
    needs: str | None = None  # programa que precisa existir (ex.: "npm")


@dataclass
class CheckResult:
    name: str
    status: str               # PASS | FAIL | SKIP
    output: str = ""
    duration_s: float = 0.0
    command: str | None = None


@dataclass
class Problem:
    path: str
    line: int
    message: str
    source: str = ""


def python_command() -> str | None:
    """Python do sistema (no .exe empacotado, sys.executable é o próprio app)."""
    # No Windows, "python" pode ser só o atalho da Microsoft Store; o lançador "py" é confiável.
    names = ("py", "python") if os.name == "nt" else ("python3", "python")
    for name in names:
        if shutil.which(name):
            return name
    return None


def plan_checks(root: Path) -> list[Check]:
    root = Path(root)
    checks: list[Check] = []
    py = python_command()
    has_py = any(root.glob("*.py")) or any(root.glob("*/*.py"))
    if has_py:
        checks.append(Check("Compilação Python", f"{py} -m compileall -q -x \"(\\.venv|venv|node_modules)\" ." if py else None, needs="python"))
        tests = (root / "tests").is_dir() or any(root.glob("test_*.py")) or any(root.glob("*/test_*.py"))
        if tests:
            checks.append(Check("Testes (pytest)", f"{py} -m pytest -q" if py else None, needs="python"))

    pkg = root / "package.json"
    if pkg.exists():
        try:
            scripts = json.loads(pkg.read_text(encoding="utf-8")).get("scripts", {}) or {}
        except (ValueError, OSError):
            scripts = {}
        if not (root / "node_modules").exists():
            checks.append(Check("Dependências (npm install)", "npm install --no-audit --no-fund", needs="npm"))
        if "lint" in scripts:
            checks.append(Check("Lint", "npm run lint", needs="npm"))
        if "build" in scripts:
            checks.append(Check("Build", "npm run build", needs="npm"))
        test = scripts.get("test", "")
        if test and "no test specified" not in test:
            checks.append(Check("Testes (npm)", "npm test", needs="npm"))

    if any(root.glob("*.sln")) or any(root.glob("*.csproj")):
        checks.append(Check("Build (.NET)", "dotnet build --nologo", needs="dotnet"))
        checks.append(Check("Testes (.NET)", "dotnet test --nologo", needs="dotnet"))
    if (root / "Cargo.toml").exists():
        checks.append(Check("Build (Rust)", "cargo build", needs="cargo"))
        checks.append(Check("Testes (Rust)", "cargo test", needs="cargo"))
    if (root / "go.mod").exists():
        checks.append(Check("Build (Go)", "go build ./...", needs="go"))
        checks.append(Check("Testes (Go)", "go test ./...", needs="go"))
    if (root / "pom.xml").exists():
        checks.append(Check("Testes (Maven)", "mvn -q test", needs="mvn"))
    elif (root / "gradlew.bat").exists() or (root / "gradlew").exists():
        wrapper = ".\\gradlew.bat" if os.name == "nt" else "./gradlew"
        checks.append(Check("Testes (Gradle)", f"{wrapper} test", needs=None))

    checks.append(Check("Segredos no código", None))
    return checks


def scan_secrets(root: Path, limit: int = 50) -> list[str]:
    found = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in EXPORT_SKIP]
        for f in filenames:
            p = Path(dirpath) / f
            if p.suffix.lower() not in TEXT_EXT and not f.startswith(".env"):
                continue
            try:
                if p.stat().st_size > 1024 * 1024:
                    continue
                text = p.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            for i, line in enumerate(text.splitlines(), 1):
                if redact(line)[1]:
                    found.append(f"{p.relative_to(root).as_posix()}:{i}: possível segredo exposto")
                    if len(found) >= limit:
                        return found
    return found


def run_check(check: Check, root: Path, toolbox) -> CheckResult:
    started = time.perf_counter()
    if check.command is None and check.name == "Segredos no código":
        hits = scan_secrets(root)
        status = "FAIL" if hits else "PASS"
        out = "\n".join(hits) if hits else "Nenhuma senha ou chave encontrada nos arquivos."
        return CheckResult(check.name, status, out, round(time.perf_counter() - started, 2))
    if check.command is None or (check.needs and not shutil.which(check.needs)):
        need = check.needs or "programa necessário"
        return CheckResult(check.name, "SKIP", f"'{need}' não encontrado neste computador.", 0.0, check.command)
    out = toolbox.run_command(check.command)
    m = re.search(r"\[código de saída: (-?\d+)", out)
    status = "PASS" if m and m.group(1) == "0" else "FAIL"
    return CheckResult(check.name, status, out, round(time.perf_counter() - started, 2), check.command)


_PATTERNS = [
    re.compile(r'File "(?P<path>[^"]+)", line (?P<line>\d+)(?:, in .*)?\s*\n\s*(?P<msg>.*)'),
    re.compile(r"^(?P<path>[^\s:()\[\]]+\.\w{1,5})\((?P<line>\d+),\d+\): (?P<msg>(?:error|warning).*)$", re.M),
    re.compile(r"^(?P<path>(?:[A-Za-z]:)?[^\s:()\[\]]+\.\w{1,5}):(?P<line>\d+):(?:\d+:)?\s*(?P<msg>.+)$", re.M),
]


def parse_problems(output: str, root: Path, source: str = "") -> list[Problem]:
    """Extrai arquivo:linha: mensagem de saídas de Python, pytest, TypeScript, .NET, gcc, eslint..."""
    root = Path(root).resolve()
    seen, out = set(), []
    for rx in _PATTERNS:
        for m in rx.finditer(output):
            raw = m.group("path").strip()
            p = Path(raw)
            p = (p if p.is_absolute() else root / p).resolve()
            if root not in p.parents or not p.exists():
                continue
            rel = p.relative_to(root).as_posix()
            key = (rel, int(m.group("line")))
            if key in seen:
                continue
            seen.add(key)
            out.append(Problem(rel, key[1], m.group("msg").strip()[:300], source))
    return out
