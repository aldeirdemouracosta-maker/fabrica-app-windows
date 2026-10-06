
from __future__ import annotations

from dataclasses import dataclass, asdict
from pathlib import Path
import json
import os
import subprocess
import sys
import time

from app.sandbox.runner import SandboxRunner, SandboxPolicy


@dataclass
class GateResult:
    name: str
    status: str   # PASS | FAIL | SKIP | ERROR
    command: list[str]
    returncode: int | None
    duration_s: float
    output: str

    def to_dict(self):
        return asdict(self)


class GateRunner:
    """
    Execução restrita de checks conhecidos.

    Importante:
    - NÃO usa shell=True;
    - NÃO aceita comandos arbitrários do modelo;
    - roda somente gates definidos pelo aplicativo;
    - aplica timeout;
    - executa dentro do diretório do projeto.

    Isto reduz risco, mas não equivale a uma sandbox de SO completa.
    """

    def __init__(self, timeout_s: int = 90):
        self.timeout_s = timeout_s

    def detect_gates(self, project_root: Path, stack: str) -> list[str]:
        root = Path(project_root)
        stack_l = (stack or "").lower()
        gates = ["security_check"]

        if "python" in stack_l:
            gates.append("python_compile")
            if (root / "tests").exists():
                gates.append("pytest")
        elif "node" in stack_l or "javascript" in stack_l or "typescript" in stack_l:
            if (root / "package.json").exists():
                gates.append("node_syntax")
                gates.append("npm_test")
        elif "rust" in stack_l:
            gates.append("cargo_check")
        elif "c / c++" in stack_l or "c++" in stack_l:
            gates.append("cmake_configure")
        elif "java" in stack_l:
            gates.append("java_build")
        elif "go" in stack_l:
            gates.append("go_test")
        elif ".net" in stack_l or "c#" in stack_l:
            gates.append("dotnet_build")

        return gates

    def run_all(self, project_root: Path, stack: str) -> list[GateResult]:
        root = Path(project_root).resolve()
        results = []
        for gate in self.detect_gates(root, stack):
            results.append(self.run_gate(root, gate))
        return results

    def run_gate(self, root: Path, gate: str) -> GateResult:
        root = Path(root).resolve()

        if gate == "security_check":
            return self._security_check(root)

        command = self._command_for(root, gate)
        if command is None:
            return GateResult(gate, "SKIP", [], None, 0.0, "Ferramenta ou configuração não disponível.")

        return self._run_process(root, gate, command)

    def _command_for(self, root: Path, gate: str) -> list[str] | None:
        if gate == "python_compile":
            return [sys.executable, "-m", "compileall", "-q", "."]
        if gate == "pytest":
            return [sys.executable, "-m", "pytest", "-q"]
        if gate == "node_syntax":
            package = root / "package.json"
            if not package.exists():
                return None
            # Node não possui um check de projeto inteiro padronizado.
            # Aqui validamos package.json via Node quando disponível.
            return ["node", "-e", "JSON.parse(require('fs').readFileSync('package.json','utf8')); console.log('package.json OK')"]
        if gate == "npm_test":
            return ["npm", "test", "--", "--runInBand"]
        if gate == "cargo_check":
            return ["cargo", "check"]
        if gate == "cmake_configure":
            return ["cmake", "-S", ".", "-B", ".fabrica/build-check"]
        if gate == "java_build":
            if (root / "gradlew.bat").exists():
                return [str(root / "gradlew.bat"), "build", "--no-daemon"]
            if (root / "pom.xml").exists():
                return ["mvn", "-q", "-DskipTests=false", "test"]
            return None
        if gate == "go_test":
            return ["go", "test", "./..."]
        if gate == "dotnet_build":
            return ["dotnet", "build", "--nologo"]
        return None

    def _run_process(self, root: Path, name: str, command: list[str]) -> GateResult:
        policy = SandboxPolicy(
            timeout_s=self.timeout_s,
            copy_project=True,
            preserve_temp=False,
            network_policy="not_enforced",
        )
        runner = SandboxRunner(policy)
        started = time.perf_counter()

        try:
            result = runner.run(command, root)
            output = (result.stdout + ("\n" if result.stdout and result.stderr else "") + result.stderr).strip()
            status_map = {
                "PASS": "PASS",
                "FAIL": "FAIL",
                "TIMEOUT": "ERROR",
                "CANCELLED": "ERROR",
            }
            status = status_map.get(result.status, "ERROR")

            note = (
                f"\n\n[Sandbox] nível={result.isolation_level}; "
                f"rede_bloqueada={result.network_enforced}; "
                f"memoria_limitada={result.memory_limit_enforced}; "
                f"processos_encerrados={result.killed_processes}"
            )
            return GateResult(
                name=name,
                status=status,
                command=command,
                returncode=result.returncode,
                duration_s=result.duration_s,
                output=(output + note)[-30000:],
            )
        except FileNotFoundError as e:
            return GateResult(name, "SKIP", command, None, round(time.perf_counter() - started, 3), str(e))
        except Exception as e:
            # Missing executables usually surface through Popen here.
            if isinstance(e, OSError):
                return GateResult(name, "SKIP", command, None, round(time.perf_counter() - started, 3), str(e))
            return GateResult(name, "ERROR", command, None, round(time.perf_counter() - started, 3), str(e))

    def _security_check(self, root: Path) -> GateResult:
        started = time.perf_counter()
        findings = []

        # Heurísticas simples e transparentes; não são um antivírus.
        risky_names = {
            "autorun.inf", "desktop.ini"
        }
        risky_exts = {
            ".scr", ".pif", ".com"
        }

        count = 0
        for p in root.rglob("*"):
            if not p.is_file():
                continue
            if ".git" in p.parts or ".fabrica" in p.parts or "node_modules" in p.parts:
                continue
            count += 1
            if count > 10000:
                findings.append("Varredura truncada em 10.000 arquivos.")
                break

            if p.name.lower() in risky_names:
                findings.append(f"arquivo sensível: {p.relative_to(root)}")
            if p.suffix.lower() in risky_exts:
                findings.append(f"extensão executável incomum: {p.relative_to(root)}")

        duration = time.perf_counter() - started
        if findings:
            return GateResult(
                "security_check", "FAIL", [], 1, round(duration, 3),
                "\n".join(findings[:100])
            )
        return GateResult(
            "security_check", "PASS", [], 0, round(duration, 3),
            "Nenhum achado pelas heurísticas locais básicas."
        )


def summarize_results(results: list[GateResult]) -> dict:
    summary = {"PASS": 0, "FAIL": 0, "SKIP": 0, "ERROR": 0, "total": len(results)}
    for r in results:
        summary[r.status] = summary.get(r.status, 0) + 1
    return summary


def save_report(project_root: Path, results: list[GateResult]) -> Path:
    root = Path(project_root).resolve()
    out_dir = root / ".fabrica" / "reports"
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    out = out_dir / f"gates-{stamp}.json"
    payload = {
        "summary": summarize_results(results),
        "results": [r.to_dict() for r in results],
    }
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return out


def conclusion_score(results: list[GateResult]) -> int | None:
    """Percentual (0–100) de gates executados que passaram.

    SKIP não conta (ferramenta ausente não é aprovação nem reprovação).
    Retorna None quando nenhum gate foi efetivamente executado.
    """
    executed = [r for r in results if r.status != "SKIP"]
    if not executed:
        return None
    passed = sum(1 for r in executed if r.status == "PASS")
    return round(100 * passed / len(executed))
