"""Atualizações do próprio Fábrica via git (funciona com qualquer servidor git)."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import shutil
import subprocess

GIT_TIMEOUT = 60


@dataclass
class SelfUpdateStatus:
    ok: bool
    branch: str = ""
    available: int = 0
    commits: list[str] = field(default_factory=list)
    local_changes: bool = False
    requirements_changed: bool = False
    error: str = ""


class SelfUpdater:
    def __init__(self, repo_root: Path):
        self.root = Path(repo_root)

    def _git(self, *args, timeout=GIT_TIMEOUT) -> subprocess.CompletedProcess:
        git = shutil.which("git")
        if not git:
            raise RuntimeError("git não está instalado.")
        return subprocess.run(
            [git, "-C", str(self.root), *args], capture_output=True, text=True,
            timeout=timeout, env={"GIT_TERMINAL_PROMPT": "0", **_safe_env()},
        )

    def check(self) -> SelfUpdateStatus:
        if not (self.root / ".git").exists():
            return SelfUpdateStatus(False, error="O Fábrica não foi instalado a partir de um clone git.")
        try:
            branch = self._git("rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
            upstream = self._git("rev-parse", "--abbrev-ref", "@{u}")
            if upstream.returncode != 0:
                return SelfUpdateStatus(False, branch, error=f"O ramo '{branch}' não acompanha um ramo remoto.")
            fetch = self._git("fetch", "--quiet")
            if fetch.returncode != 0:
                return SelfUpdateStatus(False, branch, error="git fetch falhou: " + _last_line(fetch.stderr)
                                        + " (repositório privado? configure o acesso do git).")
            log = self._git("log", "--oneline", "--no-decorate", "-n", "50", "HEAD..@{u}")
            commits = [l for l in log.stdout.splitlines() if l.strip()]
            changed = self._git("diff", "--name-only", "HEAD", "@{u}").stdout.split()
            dirty = bool(self._git("status", "--porcelain", "--untracked-files=no").stdout.strip())
            return SelfUpdateStatus(
                True, branch, len(commits), commits, dirty,
                requirements_changed="requirements.txt" in changed,
            )
        except (subprocess.TimeoutExpired, RuntimeError) as e:
            return SelfUpdateStatus(False, error=str(e))

    def apply(self) -> tuple[bool, str]:
        """git pull --ff-only. Recusa se houver alterações locais. Devolve (ok, mensagem)."""
        status = self.check()
        if not status.ok:
            return False, status.error
        if status.local_changes:
            return False, "Há alterações locais nos arquivos do Fábrica; atualização cancelada."
        if not status.available:
            return True, "O Fábrica já está atualizado."
        before = self._git("rev-parse", "--short", "HEAD").stdout.strip()
        pull = self._git("pull", "--ff-only", "--quiet")
        if pull.returncode != 0:
            return False, "git pull falhou: " + _last_line(pull.stderr)
        msg = (f"Atualizado ({status.available} commit(s)). Reinicie o Fábrica.\n"
               f"Para voltar à versão anterior: git -C {self.root} checkout {before}")
        if status.requirements_changed:
            msg += "\nAs dependências mudaram: rode packaging/linux/install.sh de novo."
        return True, msg


def _safe_env():
    import os
    return {k: v for k, v in os.environ.items() if k != "GIT_TERMINAL_PROMPT"}


def _last_line(text: str) -> str:
    lines = [l for l in (text or "").splitlines() if l.strip()]
    return lines[-1] if lines else "erro desconhecido"
