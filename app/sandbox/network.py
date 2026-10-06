"""Bloqueio de rede para processos dos gates (Linux).

Usa, nesta ordem, o que estiver disponível e funcionando:
1. ``bwrap --unshare-net`` (bubblewrap; já cria a interface de loopback);
2. ``unshare`` com namespace de usuário + rede (loopback ativado via ``ip``).

Em Ubuntu recente, namespaces sem privilégio podem ser bloqueados pelo
AppArmor; por isso cada opção é testada de verdade antes de ser usada.
Sem nenhuma opção funcional, a rede NÃO é bloqueada e a UI informa isso.
"""
from __future__ import annotations

import os
import shutil
import subprocess

_LO_UP = 'ip link set lo up 2>/dev/null; exec "$@"'
_cached: list[str] | None | bool = False  # False = ainda não testado


def _candidates() -> list[list[str]]:
    out = []
    bwrap = shutil.which("bwrap")
    if bwrap:
        out.append([bwrap, "--dev-bind", "/", "/", "--unshare-net", "--die-with-parent", "--"])
    unshare = shutil.which("unshare")
    sh = shutil.which("sh")
    if unshare and sh:
        # Argumentos do comando chegam ao sh como "$@" (sem interpolação).
        out.append([unshare, "--user", "--map-root-user", "--net", "--", sh, "-c", _LO_UP, "fabrica-sandbox"])
    return out


def _works(prefix: list[str]) -> bool:
    try:
        cp = subprocess.run([*prefix, "true"], capture_output=True, timeout=5)
        return cp.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def network_isolation_prefix(refresh: bool = False) -> list[str] | None:
    """Prefixo de comando que executa sem rede, ou None se indisponível."""
    global _cached
    if _cached is not False and not refresh:
        return _cached  # type: ignore[return-value]
    result = None
    if os.name == "posix":
        for prefix in _candidates():
            if _works(prefix):
                result = prefix
                break
    _cached = result
    return result
