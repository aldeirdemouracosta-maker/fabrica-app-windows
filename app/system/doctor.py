"""Diagnóstico rápido ("doctor", ideia do Aether Agent): o que o Fábrica precisa para
funcionar e como corrigir o que faltar."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import shutil
import subprocess


@dataclass
class Check:
    status: str   # OK | AVISO | ERRO
    name: str
    detail: str


def is_wsl() -> bool:
    try:
        return "microsoft" in Path("/proc/version").read_text().lower()
    except OSError:
        return False


def windows_host_ip() -> str | None:
    try:
        out = subprocess.run(["ip", "route", "show", "default"], capture_output=True,
                             text=True, timeout=3).stdout.split()
        return out[out.index("via") + 1] if "via" in out else None
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def _network_check() -> Check:
    from app.sandbox.network import apparmor_blocks_userns, apparmor_fix_command, network_isolation_prefix
    name = "Rede bloqueada nos testes"
    if network_isolation_prefix():
        return Check("OK", name, "ativo")
    if not shutil.which("bwrap"):
        return Check("AVISO", name, "indisponível: sudo apt install bubblewrap")
    if apparmor_blocks_userns():
        return Check("AVISO", name, "o AppArmor do Ubuntu bloqueia o bubblewrap. Para liberar só ele, "
                     "rode no terminal:\n" + apparmor_fix_command() + "\ne reabra o Fábrica.")
    return Check("AVISO", name, "o bubblewrap está instalado mas falhou ao isolar a rede "
                 "(teste: bwrap --ro-bind / / --unshare-net true)")


def run_doctor(router, project_root=None, data_dir=None) -> list[Check]:
    checks: list[Check] = []
    profile, model = router.resolved_target("code")
    online = router.health("code")
    if online:
        real_model = router._resolve_model(profile, model)
        ctx, max_tokens = router.context_budget("code")
        checks.append(Check("OK", "Servidor de IA", f"{profile.name} em {profile.base_url} • modelo {real_model}"))
        checks.append(Check("OK" if ctx >= 12000 else "AVISO", "Contexto",
                            f"{ctx} tokens (resposta até {max_tokens})"
                            + ("" if ctx >= 12000 else " — recomendo iniciar o llama-server com -c 16384")))
    else:
        hint = "Inicie o servidor (ex.: llama-server -m modelo.gguf -c 16384 --jinja --port 8080)."
        if is_wsl() and "127.0.0.1" in profile.base_url:
            ip = windows_host_ip()
            hint += (f" No WSL, se o llama-server roda no Windows, use http://{ip or '<IP do Windows>'}:8080/v1 "
                     "no perfil (IA / APIs) e inicie-o com --host 0.0.0.0.")
        checks.append(Check("ERRO", "Servidor de IA", f"sem resposta em {profile.base_url}. {hint}"))

    checks.append(_network_check())
    for tool, why, level in (("git", "Atualização e histórico do Fábrica", "AVISO"),
                             ("rg", "busca rápida do agente (sudo apt install ripgrep)", "AVISO")):
        checks.append(Check("OK", tool, shutil.which(tool)) if shutil.which(tool)
                      else Check(level, tool, f"não encontrado — {why}"))
    from app.agent.lint import _ruff_path
    checks.append(Check("OK", "ruff", _ruff_path()) if _ruff_path()
                  else Check("AVISO", "ruff", "não encontrado — rode packaging/linux/install.sh de novo"))

    if project_root:
        from app.gates.runner import GateRunner
        py = GateRunner.python_for(Path(project_root))
        if py:
            try:
                ok = subprocess.run([py, "-c", "import pytest"], capture_output=True, timeout=20).returncode == 0
            except (OSError, subprocess.SubprocessError):
                ok = False
            checks.append(Check("OK" if ok else "AVISO", "pytest no projeto",
                                f"{py}" + ("" if ok else " — sem pytest: os testes Python aparecerão como SKIP")))
    if data_dir:
        free_gb = shutil.disk_usage(Path(data_dir)).free / 1e9
        checks.append(Check("OK" if free_gb > 2 else "AVISO", "Espaço em disco", f"{free_gb:.1f} GB livres"))
    if is_wsl():
        checks.append(Check("OK", "WSL", "detectado — projetos dentro do Linux (~/...) são bem mais rápidos que /mnt/c"))
    return checks


def format_checks(checks: list[Check]) -> str:
    icon = {"OK": "✓", "AVISO": "⚠", "ERRO": "✖"}
    return "\n".join(f"{icon.get(c.status, '?')} {c.name}: {c.detail}" for c in checks)
