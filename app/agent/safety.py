"""Proteções de uma proposta da IA antes de ela poder ser aplicada.

Ordem (nada disto altera o projeto original):
1. escopo   — lista de arquivos permitidos, limites e suíte de avaliação protegida;
2. cópia    — a proposta é montada numa cópia temporária;
3. sintaxe  — os arquivos alterados são conferidos na cópia;
4. testes   — só comandos já aprovados pelo usuário, na cópia, sem rede e com tempo limite.

O resultado é um ``ProposalReport``. "Modelo respondeu" nunca significa "proposta válida",
e "não verificado" (sem testes configurados) nunca vira "aprovado".
"""
from __future__ import annotations
from app.agent.rattle_policy import policy as choose

import fnmatch
import hashlib
import json
import re
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from app.agent.proposal import ChangeProposal, ProposalError

# Suíte de avaliação: a IA não pode alterar nem criar estes arquivos.
DEFAULT_PROTECTED = (
    "tests/*", "test/*", "*/tests/*", "*/test/*", "__tests__/*", "*/__tests__/*",
    "test_*.py", "*/test_*.py", "*_test.py", "*/*_test.py", "conftest.py", "*/conftest.py",
    "*.test.*", "*.spec.*", "evaluation/*", "avaliacao/*", "avaliação/*",
    ".fabrica/*", ".git/*", ".github/*",
)
COPY_IGNORE = shutil.ignore_patterns(
    ".git", ".fabrica", "node_modules", ".venv", "venv", "__pycache__", ".pytest_cache",
    ".mypy_cache", ".ruff_cache", "*.pyc",
)

STATE_INVALID = "proposta inválida"
STATE_TESTS_FAILED = "testes falharam"
STATE_READY = "pronta para aprovação"

TESTS_PASSED = "aprovados"
TESTS_FAILED = "falharam"
TESTS_NOT_VERIFIED = "não verificado"


class ScopeError(ProposalError):
    pass


class ProposalBlocked(RuntimeError):
    """Tentativa de aplicar uma proposta que não está pronta para aprovação."""


@dataclass
class ProposalPolicy:
    allowed_files: tuple[str, ...] | None = None   # None = sem lista (só limites)
    max_files: int = 8
    max_file_bytes: int = 200_000
    max_total_bytes: int = 600_000
    protected: tuple[str, ...] = DEFAULT_PROTECTED
    allow_protected: bool = False
    test_commands: tuple[tuple[str, ...], ...] = ()  # aprovados pelo usuário, nunca do modelo
    require_tests: bool = False
    test_timeout_s: int = 120
    # "all_pass": todos os testes aprovados precisam passar na cópia.
    # "no_regression": roda também no original; libera se nenhum teste que passava
    # deixar de passar e ao menos um teste passar a passar (útil em projeto que já falha).
    test_mode: str = "all_pass"
    # Rodadas de correção com o resultado real da verificação (0 = desligado; máximo 1).
    feedback_rounds: int = 1

    def with_files(self, files) -> "ProposalPolicy":
        files = tuple(normalize_rel(f) for f in files if f and f.strip())
        return ProposalPolicy(**{**self.__dict__, "allowed_files": files or None})


def normalize_rel(rel: str) -> str:
    rel = rel.strip().replace("\\", "/")
    while rel.startswith("./"):
        rel = rel[2:]
    return rel


@dataclass
class TestRun:
    command: list[str]
    status: str          # PASS | FAIL | TIMEOUT | ERROR | NOT_RUN
    returncode: int | None
    duration_s: float
    output: str
    network_blocked: bool | None = None
    junit: dict | None = None


@dataclass
class ProposalReport:
    valid: bool = False
    scope_problems: list[str] = field(default_factory=list)
    syntax_problems: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    tests: str = TESTS_NOT_VERIFIED
    test_runs: list[TestRun] = field(default_factory=list)
    tests_note: str = ""
    require_tests: bool = False
    original_hashes: dict = field(default_factory=dict)   # caminho -> sha256 | None
    proposal_digest: str = ""
    comparison: dict | None = None   # modo sem regressões: antes/depois por teste
    attempts: list = field(default_factory=list)   # histórico das tentativas (com feedback)

    @property
    def problems(self) -> list[str]:
        return self.scope_problems + self.syntax_problems

    @property
    def state(self) -> str:
        result = choose(12, bool(self.valid), bool(self.problems), self.tests == TESTS_FAILED,
                        self.tests == TESTS_NOT_VERIFIED, bool(self.require_tests))
        return {40: STATE_INVALID, 41: STATE_TESTS_FAILED, 42: STATE_READY}[result]

    @property
    def can_apply(self) -> bool:
        return self.state == STATE_READY

    def describe(self) -> str:
        lines = ["modelo respondeu"]
        if len(self.attempts) > 1:
            lines += [f"  · {a}" for a in self.attempts]
        if self.problems:
            lines.append(f"{STATE_INVALID}:")
            lines += [f"  - {p}" for p in self.problems]
        else:
            lines.append("estrutura, escopo e sintaxe: ok")
        for w in self.warnings:
            lines.append(f"aviso: {w}")
        if not self.problems:
            c = self.comparison
            if c:
                head = (f"testes (modo sem regressões, na cópia, sem rede): "
                        f"{c['baseline_passed']} → {c['passed']} de {c['total']} passam")
                lines.append(head + (" — aprovados" if self.tests == TESTS_PASSED
                                     else " — FALHARAM" if self.tests == TESTS_FAILED else ""))
                gains = c["gains"]
                lines.append("  novos acertos: " + (", ".join(gains[:8]) + (" …" if len(gains) > 8 else "")
                                                      if gains else "nenhum"))
                regs = c["regressions"]
                lines.append("  regressões: " + (", ".join(regs[:8]) + (" …" if len(regs) > 8 else "")
                                                if regs else "nenhuma"))
            elif self.tests == TESTS_PASSED:
                lines.append("testes (na cópia, sem rede): aprovados")
            elif self.tests == TESTS_FAILED:
                lines.append("testes (na cópia, sem rede): FALHARAM")
            else:
                note = f" — {self.tests_note}" if self.tests_note else ""
                lines.append(f"testes: não verificado{note}")
            for run in self.test_runs:
                if run.status != "PASS":
                    tail = "\n".join(run.output.strip().splitlines()[-12:])
                    lines.append(f"  $ {' '.join(run.command)} → {run.status}\n{tail}")
        if self.state == STATE_TESTS_FAILED and self.tests == TESTS_NOT_VERIFIED:
            lines.append("testes exigidos e nenhum foi executado")
        lines.append(f"estado: {self.state}")
        return "\n".join(lines)


def feedback_for(report: ProposalReport, max_chars: int = 3500) -> str:
    """Resumo do que a verificação encontrou, para uma segunda rodada do modelo.

    Só o necessário: erros de sintaxe/escopo, nomes dos testes que falharam e as linhas de
    asserção ("E ...") do pytest. Não inclui o código-fonte dos testes.
    """
    parts: list[str] = []
    for item in report.scope_problems:
        parts.append(f"- ESCOPO: {item}")
    for item in report.syntax_problems:
        parts.append(f"- SINTAXE: {item}")
    if report.tests == TESTS_FAILED:
        c = report.comparison
        if c:
            if c["regressions"]:
                parts.append("- Testes que PASSAVAM e deixaram de passar: " + ", ".join(c["regressions"][:10]))
            if not c["gains"]:
                parts.append("- Nenhum teste que falhava passou a passar.")
        for run in report.test_runs:
            if run.status == "TIMEOUT":
                parts.append("- Os testes excederam o tempo limite (a proposta pode ter laço infinito ou ser lenta demais).")
            elif run.status != "PASS":
                keep = [ln.strip() for ln in run.output.splitlines()
                        if ln.startswith(("E ", "FAILED ", "ERROR ")) or "Error" in ln[:40]]
                if keep:
                    parts.append("- Saída dos testes (linhas de falha):\n  " + "\n  ".join(keep[:30]))
                else:
                    tail = [ln for ln in run.output.strip().splitlines()[-8:]]
                    parts.append("- Saída dos testes (final):\n  " + "\n  ".join(tail))
    text = "\n".join(parts)
    text = re.sub(r"/(?:tmp|var|home|root|private)/[^\s:\"']*/(fabrica-verify-[^/\s]+/(?:projeto|baseline)/)?", "", text)
    return text[:max_chars]


def sha256_file(path: Path) -> str | None:
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest() if Path(path).exists() else None
    except OSError:
        return None


def resolve_in_root(root: Path, rel: str) -> Path:
    """Caminho dentro do projeto, sem criar nada. Levanta ScopeError se escapar."""
    root = Path(root).resolve()
    rel = normalize_rel(rel)
    if not rel or rel.startswith("/") or (len(rel) > 1 and rel[1] == ":"):
        raise ScopeError(f"caminho absoluto ou vazio recusado: {rel or '(vazio)'}")
    target = (root / rel).resolve()
    if target == root or root not in target.parents:
        raise ScopeError(f"caminho fora do projeto recusado: {rel}")
    return target


def _matches_allowed(rel: str, allowed: tuple[str, ...]) -> bool:
    for item in allowed:
        if item.endswith("/"):
            if rel.startswith(item):
                return True
        elif rel == item:
            return True
    return False


def _is_protected(rel: str, patterns) -> bool:
    low = rel.lower()
    return any(fnmatch.fnmatch(low, pat) or fnmatch.fnmatch(Path(low).name, pat) for pat in patterns)


def proposal_digest(proposal: ChangeProposal) -> str:
    h = hashlib.sha256()
    for ch in sorted(proposal.changes, key=lambda c: c.path):
        h.update(ch.path.encode("utf-8") + b"\0" + ch.content.encode("utf-8") + b"\0")
    return h.hexdigest()


def check_scope(root: Path, proposal: ChangeProposal, policy: ProposalPolicy) -> list[str]:
    """Todos os problemas de escopo. A proposta é aceita inteira ou rejeitada inteira."""
    problems: list[str] = []
    root = Path(root).resolve()
    changes = proposal.changes
    if len(changes) > policy.max_files:
        problems.append(f"{len(changes)} arquivos na proposta; o limite é {policy.max_files}")
    total = 0
    for ch in changes:
        rel = normalize_rel(ch.path)
        try:
            resolve_in_root(root, rel)
        except ScopeError as exc:
            problems.append(str(exc))
            continue
        size = len(ch.content.encode("utf-8"))
        flags = choose(18, policy.allowed_files is not None and not _matches_allowed(rel, policy.allowed_files),
                       not policy.allow_protected and _is_protected(rel, policy.protected),
                       size > policy.max_file_bytes)
        if flags & 1:
            problems.append(f"{rel}: fora da lista de arquivos permitidos ({', '.join(policy.allowed_files)})")
        if flags & 2:
            problems.append(f"{rel}: faz parte da suíte de avaliação/arquivos protegidos e não pode ser alterado")
        total += size
        if flags & 4:
            problems.append(f"{rel}: {size} bytes excede o limite de {policy.max_file_bytes} por arquivo")
    if total > policy.max_total_bytes:
        problems.append(f"proposta com {total} bytes excede o limite de {policy.max_total_bytes}")
    return problems


def check_syntax(rel: str, content: str) -> str | None:
    """Mensagem de erro, ou None se a sintaxe está ok / o tipo não é verificável."""
    suffix = Path(rel).suffix.lower()
    try:
        if suffix in (".py", ".pyw"):
            compile(content, rel, "exec", dont_inherit=True)
        elif suffix == ".json":
            json.loads(content)
        elif suffix == ".toml":
            import tomllib
            tomllib.loads(content)
    except SyntaxError as exc:
        return f"{rel}: erro de sintaxe na linha {exc.lineno}: {exc.msg}"
    except ValueError as exc:  # json, toml, bytes nulos
        return f"{rel}: conteúdo inválido: {exc}"
    return None


def load_verify_mode(root: Path) -> str | None:
    path = Path(root) / ".fabrica" / "verify.json"
    try:
        mode = json.loads(path.read_text(encoding="utf-8")).get("mode")
    except (OSError, ValueError, AttributeError):
        return None
    return mode if mode in ("all_pass", "no_regression") else None


def load_verify_config(root: Path) -> tuple[list[list[str]], int | None]:
    """Comandos de teste aprovados pelo usuário em ``.fabrica/verify.json``.

    Formato: {"commands": [["python", "-m", "pytest", "-q"]], "timeout_s": 120}
    A IA não consegue escrever esse arquivo (``.fabrica`` é protegido).
    """
    path = Path(root) / ".fabrica" / "verify.json"
    if not path.is_file():
        return [], None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        cmds = [list(c) for c in data.get("commands", [])
                if isinstance(c, list) and c and all(isinstance(x, str) and x for x in c)]
        timeout = data.get("timeout_s")
        return cmds, timeout if isinstance(timeout, int) and timeout > 0 else None
    except (OSError, ValueError, AttributeError):
        return [], None


def approved_test_commands(root: Path, policy: ProposalPolicy, work: Path) -> tuple[list[list[str]], int, str]:
    """(comandos, timeout, nota). Só entra o que o usuário configurou ou o pytest padrão."""
    cmds = [list(c) for c in policy.test_commands]
    timeout = policy.test_timeout_s
    if not cmds:
        cmds, cfg_timeout = load_verify_config(root)
        if cfg_timeout:
            timeout = cfg_timeout
    note = ""
    if not cmds:
        if (Path(root) / "tests").is_dir():
            from app.gates.runner import GateRunner
            python = GateRunner.python_for(work)
            if python:
                stop_first = [] if policy.test_mode == "no_regression" else ["-x"]
                cmds = [[python, "-m", "pytest", "-q", *stop_first, "-p", "no:cacheprovider"]]
        if not cmds:
            note = "nenhum teste configurado (use .fabrica/verify.json ou --teste)"
    return cmds, timeout, note


def _is_pytest(command) -> bool:
    return any(Path(part).name.lower() in ("pytest", "pytest.exe", "py.test") or part == "pytest"
               for part in command)


def _with_junit(command, xml_path: Path) -> list[str]:
    return list(command) + [f"--junitxml={xml_path}"] if _is_pytest(command) else list(command)


def parse_junit(path: Path) -> dict[str, str] | None:
    """{id do teste: 'passed' | 'failed' | 'skipped'} ou None se o XML não existe/é inválido."""
    import xml.etree.ElementTree as ET
    try:
        root = ET.parse(path).getroot()
    except (OSError, ET.ParseError):
        return None
    out = {}
    for case in root.iter("testcase"):
        name = f"{case.get('classname', '')}::{case.get('name', '')}".strip(":")
        if case.find("failure") is not None or case.find("error") is not None:
            out[name] = "failed"
        elif case.find("skipped") is not None:
            out[name] = "skipped"
        else:
            out[name] = "passed"
    return out


def run_tests(work: Path, commands, timeout_s: int, junit_dir: Path | None = None, tag: str = "") -> list[TestRun]:
    from app.sandbox.runner import SandboxRunner, SandboxPolicy, SandboxError
    runs = []
    for i, command in enumerate(commands):
        xml = (Path(junit_dir) / f"{tag}-{i}.xml") if junit_dir else None
        final = _with_junit(command, xml) if xml else list(command)
        runner = SandboxRunner(SandboxPolicy(
            timeout_s=timeout_s, copy_project=False, preserve_temp=False,
            memory_limit_mb=768, network_policy="block"))
        try:
            result = runner.run(final, work)
        except (SandboxError, OSError) as exc:
            runs.append(TestRun(list(command), "ERROR", None, 0.0, str(exc)))
            continue
        out = (result.stdout + ("\n" if result.stdout and result.stderr else "") + result.stderr).strip()
        run = TestRun(list(command), result.status, result.returncode, result.duration_s,
                      out[-6000:], getattr(result, "network_enforced", None))
        run.junit = parse_junit(xml) if xml else None
        runs.append(run)
    return runs


def compare_runs(base_runs, new_runs) -> dict | None:
    """Antes/depois por teste. None se a base não é utilizável (erro/timeout/sem resultado)."""
    base, new = {}, {}
    for i, (b, n) in enumerate(zip(base_runs, new_runs)):
        if b.status in ("TIMEOUT", "ERROR") or b.returncode == 5:
            return None
        if getattr(b, "junit", None) is not None:
            bj, nj = b.junit, getattr(n, "junit", None) or {}
            for k, v in bj.items():
                base[f"{i}:{k}"] = v
            for k, v in nj.items():
                new[f"{i}:{k}"] = v
            if n.status in ("TIMEOUT", "ERROR") and not nj:
                for k in bj:
                    new[f"{i}:{k}"] = "failed"
        else:   # comando sem relatório por teste: só o resultado do comando
            key = f"{i}:{' '.join(b.command)}"
            base[key] = "passed" if b.status == "PASS" else "failed"
            new[key] = "passed" if n.status == "PASS" else "failed"
    base = {k: v for k, v in base.items() if v != "skipped"}
    if not base:
        return None
    regressions = sorted(k.split(":", 1)[1] for k, v in base.items()
                         if v == "passed" and new.get(k) != "passed")
    gains = sorted(k.split(":", 1)[1] for k, v in base.items()
                   if v == "failed" and new.get(k) == "passed")
    return {
        "total": len(base),
        "baseline_passed": sum(1 for v in base.values() if v == "passed"),
        "passed": sum(1 for k in base if new.get(k) == "passed"),
        "gains": gains,
        "regressions": regressions,
    }


def verify_proposal(project_root: Path, proposal: ChangeProposal,
                    policy: ProposalPolicy | None = None) -> ProposalReport:
    """Escopo → cópia → sintaxe → testes. Não escreve nada no projeto original."""
    policy = policy or ProposalPolicy()
    root = Path(project_root).resolve()
    report = ProposalReport(require_tests=policy.require_tests,
                            proposal_digest=proposal_digest(proposal))
    for ch in proposal.changes:
        try:
            target = resolve_in_root(root, ch.path)
        except ScopeError:
            continue
        report.original_hashes[normalize_rel(ch.path)] = sha256_file(target)

    report.warnings += list(getattr(proposal, "notes", []) or [])
    report.scope_problems = check_scope(root, proposal, policy)
    if report.scope_problems:
        return report

    for ch in proposal.changes:
        err = check_syntax(normalize_rel(ch.path), ch.content)
        if err:
            report.syntax_problems.append(err)
        elif Path(ch.path).suffix.lower() not in (".py", ".pyw", ".json", ".toml"):
            report.warnings.append(f"{ch.path}: sintaxe não verificada para este tipo de arquivo")
        old = root / normalize_rel(ch.path)
        if old.is_file():
            try:
                before = old.stat().st_size
            except OSError:
                before = 0
            after = len(ch.content.encode("utf-8"))
            if before >= 500 and after < before * 0.4:
                report.warnings.append(
                    f"{ch.path}: o arquivo encolheria de {before} para {after} bytes — confira o diff")
    if report.syntax_problems:
        return report
    report.valid = True

    work = Path(tempfile.mkdtemp(prefix="fabrica-verify-"))
    try:
        copy = work / "projeto"
        shutil.copytree(root, copy, ignore=COPY_IGNORE, symlinks=True)
        # Cópia separada do original (baseline): evita que bytecode da 1ª execução vaze para a 2ª.
        mode = policy.test_mode
        if mode == "all_pass" and load_verify_mode(root) == "no_regression" and not policy.test_commands:
            mode = "no_regression"
        baseline_copy = None
        if mode == "no_regression":
            baseline_copy = work / "baseline"
            shutil.copytree(root, baseline_copy, ignore=COPY_IGNORE, symlinks=True)
        for ch in proposal.changes:
            target = copy / normalize_rel(ch.path)
            if target.is_symlink():
                target.unlink()
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(ch.content, encoding="utf-8")

        eff = policy if mode == policy.test_mode else ProposalPolicy(**{**policy.__dict__, "test_mode": mode})
        commands, timeout, note = approved_test_commands(root, eff, copy)
        if not commands:
            report.tests, report.tests_note = TESTS_NOT_VERIFIED, note
            return report
        if mode == "no_regression":
            junit_dir = work / "junit"
            junit_dir.mkdir()
            base_runs = run_tests(baseline_copy, commands, timeout, junit_dir, "base")
            report.test_runs = run_tests(copy, commands, timeout, junit_dir, "novo")
            comp = compare_runs(base_runs, report.test_runs)
            outcome = choose(13, comp is not None, bool(comp and comp["regressions"]),
                             bool(comp and comp["baseline_passed"] < comp["total"]),
                             bool(comp and comp["gains"]))
            if outcome == 43:
                report.tests = TESTS_NOT_VERIFIED
                report.tests_note = ("não foi possível medir os testes do original "
                                     "(erro, tempo esgotado ou nenhum teste coletado)")
            else:
                report.comparison = comp
                if outcome == 44:
                    report.tests = TESTS_FAILED
                elif outcome == 45:
                    report.tests = TESTS_FAILED
                    report.tests_note = "nenhum teste passou a passar"
                else:
                    report.tests = TESTS_PASSED
            if any(r.network_blocked is False for r in report.test_runs):
                report.warnings.append("o sistema não bloqueou a rede para os testes (só o limite de tempo foi aplicado)")
            return report
        report.test_runs = run_tests(copy, commands, timeout)
        statuses = [r.status for r in report.test_runs]
        no_tests = all(r.returncode == 5 for r in report.test_runs)  # pytest: nada coletado
        missing = any("No module named pytest" in r.output for r in report.test_runs)
        outcome = choose(14, no_tests, missing, all(s == "PASS" for s in statuses))
        if outcome == 43:
            report.tests = TESTS_NOT_VERIFIED
            report.tests_note = ("pytest não está instalado" if missing
                                 else "nenhum teste foi coletado")
        elif outcome == 46:
            report.tests = TESTS_PASSED
        else:
            report.tests = TESTS_FAILED
        if any(r.network_blocked is False for r in report.test_runs):
            report.warnings.append("o sistema não bloqueou a rede para os testes (só o limite de tempo foi aplicado)")
        return report
    finally:
        shutil.rmtree(work, ignore_errors=True)
