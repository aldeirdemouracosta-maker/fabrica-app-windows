
from __future__ import annotations

from dataclasses import dataclass, asdict
from pathlib import Path
import os
import platform
import shutil
import subprocess

import psutil


@dataclass
class RuntimeProbe:
    name: str
    found: bool
    path: str | None
    version: str | None


@dataclass
class GPUInfo:
    name: str
    vendor: str
    memory_mb: int | None
    source: str


@dataclass
class SystemReport:
    os_name: str
    os_version: str
    architecture: str
    cpu: str
    logical_cpus: int
    ram_gb: float
    python: str
    runtimes: list[dict]
    gpus: list[dict]
    vulkan_available: bool

    def to_dict(self):
        return asdict(self)


class SystemDiagnostics:
    def collect(self) -> SystemReport:
        return SystemReport(
            os_name=platform.system(),
            os_version=platform.version(),
            architecture=platform.machine(),
            cpu=platform.processor() or platform.machine(),
            logical_cpus=psutil.cpu_count(logical=True) or 0,
            ram_gb=round(psutil.virtual_memory().total / (1024**3), 1),
            python=platform.python_version(),
            runtimes=[asdict(x) for x in self.detect_runtimes()],
            gpus=[asdict(x) for x in self.detect_gpus()],
            vulkan_available=self.detect_vulkan(),
        )

    def detect_runtimes(self) -> list[RuntimeProbe]:
        probes = []
        commands = [
            ("Ollama", "ollama", ["--version"]),
            ("LM Studio CLI", "lms", ["--version"]),
            ("llama.cpp server", "llama-server", ["--help"]),
            ("Git", "git", ["--version"]),
            ("Node.js", "node", ["--version"]),
            ("Python", "python", ["--version"]),
        ]
        for label, exe, args in commands:
            path = shutil.which(exe)
            version = None
            if path:
                try:
                    cp = subprocess.run(
                        [path, *args],
                        capture_output=True,
                        text=True,
                        errors="replace",
                        timeout=3,
                        shell=False,
                    )
                    text = ((cp.stdout or "") + " " + (cp.stderr or "")).strip()
                    version = text.splitlines()[0][:180] if text else None
                except Exception:
                    version = None
            probes.append(RuntimeProbe(label, bool(path), path, version))
        return probes

    def detect_vulkan(self) -> bool:
        candidates = ["vulkaninfo", "vulkaninfo.exe"]
        for exe in candidates:
            path = shutil.which(exe)
            if not path:
                continue
            try:
                cp = subprocess.run(
                    [path, "--summary"],
                    capture_output=True,
                    text=True,
                    errors="replace",
                    timeout=5,
                    shell=False,
                )
                if cp.returncode == 0:
                    return True
            except Exception:
                pass

        if os.name == "nt":
            system32 = Path(os.environ.get("WINDIR", r"C:\Windows")) / "System32"
            if (system32 / "vulkan-1.dll").exists():
                return True
        return False

    def detect_gpus(self) -> list[GPUInfo]:
        if os.name == "nt":
            return self._detect_gpus_windows()
        return self._detect_gpus_unix()

    def _detect_gpus_windows(self) -> list[GPUInfo]:
        script = (
            "Get-CimInstance Win32_VideoController | "
            "Select-Object Name,AdapterRAM | ConvertTo-Json -Compress"
        )
        try:
            cp = subprocess.run(
                ["powershell", "-NoProfile", "-Command", script],
                capture_output=True,
                text=True,
                errors="replace",
                timeout=6,
                shell=False,
            )
            raw = cp.stdout.strip()
            if not raw:
                return []
            import json
            data = json.loads(raw)
            if isinstance(data, dict):
                data = [data]
            out = []
            for item in data:
                name = str(item.get("Name") or "GPU")
                ram = item.get("AdapterRAM")
                memory_mb = None
                try:
                    if ram:
                        memory_mb = int(ram) // (1024 * 1024)
                except Exception:
                    pass
                vendor = self._vendor_from_name(name)
                out.append(GPUInfo(name, vendor, memory_mb, "Win32_VideoController"))
            return out
        except Exception:
            return []

    def _detect_gpus_unix(self) -> list[GPUInfo]:
        path = shutil.which("lspci")
        if not path:
            return []
        try:
            cp = subprocess.run(
                [path],
                capture_output=True,
                text=True,
                errors="replace",
                timeout=5,
                shell=False,
            )
            out = []
            for line in cp.stdout.splitlines():
                ll = line.lower()
                if "vga compatible controller" in ll or "3d controller" in ll:
                    name = line.split(":", 2)[-1].strip()
                    out.append(GPUInfo(name, self._vendor_from_name(name), None, "lspci"))
            return out
        except Exception:
            return []

    @staticmethod
    def _vendor_from_name(name: str) -> str:
        n = name.lower()
        if "amd" in n or "radeon" in n or "ati" in n:
            return "AMD"
        if "nvidia" in n or "geforce" in n or "quadro" in n:
            return "NVIDIA"
        if "intel" in n or "arc" in n:
            return "Intel"
        return "Unknown"
