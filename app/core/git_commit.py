"""Commit git opcional depois de aplicar um DIFF (ideia do Aider): histórico legível e
desfazer com o próprio git, além dos checkpoints do Fábrica."""
from __future__ import annotations

from pathlib import Path
import shutil
import subprocess


def is_git_repo(root) -> bool:
    return (Path(root) / ".git").exists() and shutil.which("git") is not None


def commit_files(root, paths: list[str], summary: str) -> tuple[bool, str]:
    """Faz commit só dos arquivos alterados pela IA. Devolve (ok, mensagem)."""
    git = shutil.which("git")
    if not git or not paths:
        return False, "git indisponível ou nada para commitar."
    title = (summary or "Alterações do agente").replace("\n", " ").strip()
    title = title.removeprefix("Agente: ")[:72]
    message = f"{title}\n\nAlterações geradas pelo agente do Fábrica e aprovadas no DIFF."

    def run(*args):
        return subprocess.run([git, "-C", str(root), *args], capture_output=True, text=True, timeout=60)

    add = run("add", "--", *paths)
    if add.returncode != 0:
        return False, add.stderr.strip() or "git add falhou"
    cp = run("commit", "-m", message, "--", *paths)
    if cp.returncode != 0:
        out = (cp.stderr or cp.stdout).strip()
        return False, out.splitlines()[-1] if out else "git commit falhou"
    sha = run("rev-parse", "--short", "HEAD").stdout.strip()
    return True, f"Commit {sha}: {title}"
