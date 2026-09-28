
from __future__ import annotations

from dataclasses import dataclass, asdict
from pathlib import Path
import os
import platform
import shutil
import subprocess
import sys


@dataclass
class WindowsCheck:
    name: str
    status: str   # PASS | WARN | FAIL | SKIP
    details: str


@dataclass
class WindowsValidationReport:
    platform: str
    checks: list[WindowsCheck]

    @property
    def overall(self):
        if any(c.status == "FAIL" for c in self.checks):
            return "FAIL"
        if any(c.status == "WARN" for c in self.checks):
            return "WARN"
        if all(c.status == "SKIP" for c in self.checks):
            return "SKIP"
        return "PASS"

    def to_dict(self):
        return {
            "platform": self.platform,
            "overall": self.overall,
            "checks": [asdict(x) for x in self.checks],
        }


class WindowsValidator:
    def __init__(self, app_root: Path):
        self.app_root = Path(app_root).resolve()

    def run(self) -> WindowsValidationReport:
        checks = []
        checks.append(self._check_python())
        checks.append(self._check_paths())
        checks.append(self._check_runtime_files())
        checks.append(self._check_pyinstaller())
        checks.append(self._check_inno_setup())
        checks.append(self._check_ollama())
        checks.append(self._check_lmstudio())
        checks.append(self._check_llamacpp())
        checks.append(self._check_vulkan())
        checks.append(self._check_job_objects())

        return WindowsValidationReport(
            platform=platform.system(),
            checks=checks,
        )

    def _check_python(self):
        ok = sys.version_info >= (3, 10)
        return WindowsCheck(
            "Python >= 3.10",
            "PASS" if ok else "FAIL",
            sys.version.split()[0],
        )

    def _check_paths(self):
        required = [
            self.app_root / "run.py",
            self.app_root / "app",
            self.app_root / "config",
            self.app_root / "requirements.txt",
        ]
        missing = [str(x) for x in required if not x.exists()]
        return WindowsCheck(
            "Estrutura do projeto",
            "PASS" if not missing else "FAIL",
            "OK" if not missing else "Ausentes: " + ", ".join(missing),
        )

    def _check_runtime_files(self):
        spec = self.app_root / "Fabrica-App.spec"
        iss = self.app_root / "installer" / "Fabrica-App.iss"
        missing = [str(x) for x in (spec, iss) if not x.exists()]
        return WindowsCheck(
            "Arquivos de build",
            "PASS" if not missing else "FAIL",
            "PyInstaller + Inno Setup presentes" if not missing else "Ausentes: " + ", ".join(missing),
        )

    def _check_pyinstaller(self):
        found = shutil.which("pyinstaller") is not None
        return WindowsCheck(
            "PyInstaller",
            "PASS" if found else "WARN",
            shutil.which("pyinstaller") or "Não instalado no ambiente atual",
        )

    def _check_inno_setup(self):
        if os.name != "nt":
            return WindowsCheck("Inno Setup", "SKIP", "Só pode ser validado no Windows.")
        candidates = [
            Path(os.environ.get("ProgramFiles(x86)", "")) / "Inno Setup 6" / "ISCC.exe",
            Path(os.environ.get("ProgramFiles", "")) / "Inno Setup 6" / "ISCC.exe",
        ]
        found = next((p for p in candidates if str(p) and p.exists()), None)
        return WindowsCheck(
            "Inno Setup",
            "PASS" if found else "WARN",
            str(found) if found else "ISCC.exe não encontrado",
        )

    def _probe(self, label, exe, args):
        path = shutil.which(exe)
        if not path:
            return WindowsCheck(label, "WARN", "Não encontrado no PATH")
        try:
            cp = subprocess.run(
                [path, *args],
                capture_output=True,
                text=True,
                errors="replace",
                timeout=5,
                shell=False,
            )
            text = ((cp.stdout or "") + "\n" + (cp.stderr or "")).strip()
            return WindowsCheck(label, "PASS", (text.splitlines()[0] if text else path)[:240])
        except Exception as e:
            return WindowsCheck(label, "WARN", str(e))

    def _check_ollama(self):
        return self._probe("Ollama", "ollama", ["--version"])

    def _check_lmstudio(self):
        return self._probe("LM Studio CLI", "lms", ["--version"])

    def _check_llamacpp(self):
        return self._probe("llama.cpp server", "llama-server", ["--help"])

    def _check_vulkan(self):
        if shutil.which("vulkaninfo"):
            return self._probe("Vulkan", "vulkaninfo", ["--summary"])
        if os.name == "nt":
            dll = Path(os.environ.get("WINDIR", r"C:\Windows")) / "System32" / "vulkan-1.dll"
            return WindowsCheck(
                "Vulkan",
                "PASS" if dll.exists() else "WARN",
                str(dll) if dll.exists() else "vulkan-1.dll não encontrado",
            )
        return WindowsCheck("Vulkan", "WARN", "vulkaninfo não encontrado")

    def _check_job_objects(self):
        if os.name != "nt":
            return WindowsCheck("Windows Job Objects", "SKIP", "Só pode ser validado no Windows.")
        try:
            from app.sandbox.windows_job import WindowsJobObject
            job = WindowsJobObject(memory_limit_mb=64)
            job.close()
            return WindowsCheck("Windows Job Objects", "PASS", "CreateJobObjectW/SetInformationJobObject OK")
        except Exception as e:
            return WindowsCheck("Windows Job Objects", "FAIL", str(e))
