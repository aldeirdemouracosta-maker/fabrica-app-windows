"""Uso de CPU, RAM e GPU (quando houver placa NVIDIA com nvidia-smi)."""

from __future__ import annotations

import shutil
import subprocess
import sys

import psutil


def cpu_ram() -> tuple[float, float, float]:
    mem = psutil.virtual_memory()
    return psutil.cpu_percent(interval=None), mem.used / 1024 ** 3, mem.total / 1024 ** 3


def gpu_percent() -> float | None:
    exe = shutil.which("nvidia-smi")
    if not exe:
        return None
    try:
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        out = subprocess.run([exe, "--query-gpu=utilization.gpu", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=2, creationflags=flags)
        return float(out.stdout.strip().splitlines()[0])
    except Exception:
        return None
