"""Comandos do próprio usuário no chat ("!comando"), ideia do Aether Agent.

Rodam no projeto com as permissões do usuário, como num terminal comum (não é a
sandbox dos gates e não é o agente). Nada vai para a IA sozinho: o resultado só é
enviado com "/enviar", depois de passar pela remoção de segredos.
"""
from __future__ import annotations

from dataclasses import dataclass
import os
import signal
import subprocess
import time

from app.privacy.redaction import redact_secrets

MAX_OUTPUT = 20000
MAX_SEND = 6000


@dataclass
class ShellResult:
    command: str
    cwd: str
    returncode: int | None
    output: str
    duration_s: float
    cancelled: bool = False

    def for_ai(self, question: str = "") -> str:
        text, _ = redact_secrets(self.output[-MAX_SEND:])
        command, _ = redact_secrets(self.command)
        cut = " (final da saída)" if len(self.output) > MAX_SEND else ""
        status = "cancelado" if self.cancelled else f"código de saída {self.returncode}"
        return (f"Rodei no terminal, na pasta do projeto: `{command}` ({status}).\n"
                f"Saída{cut}:\n```\n{text}\n```\n\n"
                + (question or "Explique o resultado e diga o que fazer em seguida."))


def run_shell(command: str, cwd: str, should_stop=lambda: False, timeout_s: int = 600) -> ShellResult:
    started = time.perf_counter()
    proc = subprocess.Popen(
        command, shell=True, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, errors="replace", start_new_session=(os.name != "nt"),
    )
    cancelled = False
    deadline = time.monotonic() + timeout_s
    while proc.poll() is None:
        if should_stop() or time.monotonic() > deadline:
            cancelled = True
            try:
                if os.name != "nt":
                    os.killpg(proc.pid, signal.SIGTERM)
                else:
                    # terminate() mataria só o cmd.exe; o filho seguiria segurando a saída.
                    subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)],
                                   capture_output=True, timeout=10)
            except (OSError, subprocess.TimeoutExpired):
                pass
            break
        time.sleep(0.05)
    try:
        out, _ = proc.communicate(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        out, _ = proc.communicate()
    return ShellResult(command, cwd, proc.returncode, (out or "")[-MAX_OUTPUT:],
                       round(time.perf_counter() - started, 2), cancelled)
