"""
Git e GitHub integrados.

- Git local (precisa do Git para Windows instalado): iniciar repositório, ver alterações,
  commit (inclusive automático a cada tarefa do agente), histórico, branches, reverter commit,
  enviar (push) e atualizar (pull), clonar.
- GitHub (API REST, com um token pessoal guardado no cofre do Windows): quem está conectado,
  criar repositório, listar os seus repositórios, abrir pull request e ver os builds (Actions).

O token nunca vai para arquivo nem para a URL do repositório: é passado só na hora do comando,
como cabeçalho HTTP, e mascarado em qualquer mensagem de erro.
"""

from __future__ import annotations

import base64
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

import requests

GITHUB_TOKEN = "github_token"
GITHUB_API = "https://api.github.com"
TOKEN_URL = "https://github.com/settings/tokens/new?scopes=repo,workflow&description=F%C3%A1brica%20App"
INSTALL_HINT = ("O Git não está instalado neste computador. Instale pelo PowerShell com\n"
                "    winget install --id Git.Git -e\n"
                "ou baixe em https://git-scm.com/download/win e reabra o Fábrica App.")
DEFAULT_GITIGNORE = [".fabrica/", "__pycache__/", "*.pyc", ".venv/", "venv/", "node_modules/", ".env",
                     "dist/", "build/", ".idea/", ".vs/", ".vscode/"]
_BRANCH_OK = re.compile(r"^(?!/|.*(?:\.\.|//|@\{|\.lock$|/$|\.$))[A-Za-z0-9._/\-]+$")


class GitError(RuntimeError):
    """Erro já traduzido para o usuário."""


def git_available() -> bool:
    return shutil.which("git") is not None


def _auth_args(token: str | None) -> list[str]:
    if not token:
        return []
    basic = base64.b64encode(f"x-access-token:{token}".encode()).decode()
    return ["-c", f"http.https://github.com/.extraheader=AUTHORIZATION: basic {basic}"]


def _mask(text: str, token: str | None) -> str:
    if token:
        text = text.replace(token, "[TOKEN]")
        text = text.replace(base64.b64encode(f"x-access-token:{token}".encode()).decode(), "[TOKEN]")
    return text


def _explain(err: str) -> str:
    low = err.lower()
    if "please tell me who you are" in low or "author identity unknown" in low:
        return "Informe seu nome e e-mail para os commits (campo Identidade, na página Git e GitHub)."
    if "authentication failed" in low or "could not read username" in low or "403" in low:
        return ("O GitHub recusou o acesso. Confira o token (precisa da permissão 'repo') ou se você tem "
                "acesso a este repositório.\n\n" + err)
    if "non-fast-forward" in low or "fetch first" in low or "rejected" in low:
        return ("O GitHub tem commits que você ainda não tem. Clique em ⇩ Atualizar (pull) e depois envie "
                "de novo.\n\n" + err)
    if "not a git repository" in low:
        return "Esta pasta ainda não usa Git. Clique em Iniciar Git neste projeto."
    if "would be overwritten" in low or "your local changes" in low:
        return "Há alterações sem commit que seriam perdidas. Faça um commit antes.\n\n" + err
    if "could not resolve host" in low or "unable to access" in low:
        return "Sem conexão com o servidor do repositório. Verifique a internet.\n\n" + err
    return err


def run_git(root: Path | None, *args: str, token: str | None = None, timeout: int = 180,
            check: bool = True) -> subprocess.CompletedProcess:
    if not git_available():
        raise GitError(INSTALL_HINT)
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C.UTF-8", "LANG": "C.UTF-8"}
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    try:
        proc = subprocess.run(["git", *_auth_args(token), *args], cwd=root, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=timeout, env=env, creationflags=flags,
                              stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        raise GitError(f"O Git demorou mais de {timeout} s e foi interrompido (git {args[0]}).") from None
    if check and proc.returncode != 0:
        raise GitError(_explain(_mask((proc.stderr or proc.stdout).strip(), token)))
    return proc


# ---------------------------------------------------------------- repositório local

@dataclass
class Status:
    is_repo: bool
    branch: str = ""
    upstream: str = ""
    ahead: int = 0
    behind: int = 0
    files: list[tuple[str, str]] = field(default_factory=list)   # (situação, caminho)
    remote: str = ""


STATUS_NAMES = {"M": "alterado", "A": "novo", "D": "apagado", "R": "renomeado", "C": "copiado",
                "?": "novo", "U": "conflito", "T": "alterado"}


def is_repo(root: Path) -> bool:
    return run_git(root, "rev-parse", "--is-inside-work-tree", check=False).stdout.strip() == "true"


def init_repo(root: Path) -> None:
    run_git(root, "init", "-b", "main")
    ignore = Path(root) / ".gitignore"
    existing = ignore.read_text(encoding="utf-8", errors="ignore").splitlines() if ignore.exists() else []
    missing = [e for e in DEFAULT_GITIGNORE if e not in existing]
    if missing:
        text = "\n".join(existing + ([""] if existing else []) + ["# Fábrica App"] + missing) + "\n"
        ignore.write_text(text, encoding="utf-8")


def status(root: Path) -> Status:
    if not is_repo(root):
        return Status(False)
    out = run_git(root, "status", "--porcelain=v1", "-b", "-z").stdout
    st = Status(True)
    entries = out.split("\0")
    i = 0
    while i < len(entries):
        e = entries[i]
        i += 1
        if not e:
            continue
        if e.startswith("## "):
            head = e[3:]
            m = re.match(r"(?:No commits yet on |Initial commit on )?([^.\s]+(?:\.[^.\s]+)*?)(?:\.\.\.(\S+))?(?: \[(.*)\])?$",
                         head)
            if m:
                st.branch, st.upstream = m.group(1), m.group(2) or ""
                for part in (m.group(3) or "").split(","):
                    kind, _, n = part.strip().partition(" ")
                    if kind == "ahead":
                        st.ahead = int(n)
                    elif kind == "behind":
                        st.behind = int(n)
            continue
        code, path = e[:2], e[3:]
        if code[0] in "RC":
            i += 1   # o nome antigo vem na entrada seguinte
        key = (code.strip() or "M")[0]
        st.files.append((STATUS_NAMES.get(key, key), path))
    st.remote = remote_url(root) or ""
    return st


def remote_url(root: Path) -> str | None:
    proc = run_git(root, "remote", "get-url", "origin", check=False)
    return proc.stdout.strip() or None


def set_remote(root: Path, url: str) -> None:
    if remote_url(root):
        run_git(root, "remote", "set-url", "origin", url)
    else:
        run_git(root, "remote", "add", "origin", url)


def identity(root: Path) -> tuple[str, str]:
    name = run_git(root, "config", "user.name", check=False).stdout.strip()
    email = run_git(root, "config", "user.email", check=False).stdout.strip()
    return name, email


def set_identity(root: Path, name: str, email: str) -> None:
    run_git(root, "config", "user.name", name)
    run_git(root, "config", "user.email", email)


def commit(root: Path, message: str, paths: list[str] | None = None) -> str | None:
    """Commit de tudo (ou só de `paths`). Devolve o hash curto, ou None se não havia nada."""
    message = message.strip() or "Atualização"
    if paths:
        run_git(root, "add", "-A", "--", *paths)
        staged = run_git(root, "diff", "--cached", "--name-only", "--", *paths).stdout.strip()
        if not staged:
            return None
        run_git(root, "commit", "-q", "-m", message, "--", *paths)
    else:
        run_git(root, "add", "-A")
        if run_git(root, "diff", "--cached", "--quiet", check=False).returncode == 0:
            return None
        run_git(root, "commit", "-q", "-m", message)
    return run_git(root, "rev-parse", "--short", "HEAD").stdout.strip()


@dataclass
class Commit:
    hash: str
    short: str
    author: str
    date: str
    subject: str


def log(root: Path, limit: int = 60) -> list[Commit]:
    proc = run_git(root, "log", f"-{limit}", "--date=format:%d/%m/%Y %H:%M",
                   "--pretty=format:%H%x1f%h%x1f%an%x1f%ad%x1f%s", check=False)
    if proc.returncode != 0:   # repositório sem nenhum commit ainda
        return []
    return [Commit(*line.split("\x1f", 4)) for line in proc.stdout.splitlines() if line.count("\x1f") == 4]


def show(root: Path, rev: str) -> str:
    return run_git(root, "show", "--stat", "--patch", "--format=%h %an %ad%n%n%s%n%n%b",
                   "--date=format:%d/%m/%Y %H:%M", rev).stdout


def revert(root: Path, rev: str) -> None:
    run_git(root, "revert", "--no-edit", rev)


def branches(root: Path) -> tuple[str, list[str]]:
    current = run_git(root, "branch", "--show-current").stdout.strip()
    names = run_git(root, "branch", "--format=%(refname:short)").stdout.split()
    if current and current not in names:   # repositório sem commits
        names.insert(0, current)
    return current, names


def valid_branch(name: str) -> bool:
    return bool(_BRANCH_OK.match(name or ""))


def create_branch(root: Path, name: str) -> None:
    if not valid_branch(name):
        raise GitError("Nome de branch inválido. Use letras, números, '-', '_' ou '/', sem espaços.")
    run_git(root, "switch", "-c", name)


def switch_branch(root: Path, name: str) -> None:
    run_git(root, "switch", name)


def push(root: Path, token: str | None = None) -> str:
    branch = run_git(root, "branch", "--show-current").stdout.strip()
    if not remote_url(root):
        raise GitError("Este projeto não tem repositório remoto. Clique em Publicar no GitHub primeiro.")
    proc = run_git(root, "push", "-u", "origin", branch, token=token)
    return _mask((proc.stderr + proc.stdout).strip(), token)


def pull(root: Path, token: str | None = None) -> str:
    proc = run_git(root, "pull", "--ff-only", token=token)
    return _mask((proc.stdout + proc.stderr).strip(), token)


def clone(url: str, dest: Path, token: str | None = None) -> Path:
    dest = Path(dest)
    if dest.exists() and any(dest.iterdir()):
        raise GitError(f"A pasta {dest} já existe e não está vazia.")
    dest.parent.mkdir(parents=True, exist_ok=True)
    run_git(dest.parent, "clone", url, str(dest), token=token if "github.com" in url else None, timeout=900)
    return dest


def repo_name_from_url(url: str) -> str:
    name = url.rstrip("/").rsplit("/", 1)[-1].rsplit(":", 1)[-1]
    return name[:-4] if name.endswith(".git") else name


def github_slug(url: str | None) -> tuple[str, str] | None:
    m = re.search(r"github\.com[:/]([^/\s]+)/([^/\s]+?)(?:\.git)?/?$", url or "")
    return (m.group(1), m.group(2)) if m else None


def suggest_message(files: list[tuple[str, str]]) -> str:
    if not files:
        return ""
    names = [Path(p).name for _, p in files]
    shown = ", ".join(names[:4]) + (f" e mais {len(names) - 4}" if len(names) > 4 else "")
    return f"Atualiza {shown}"


# ---------------------------------------------------------------- GitHub (API)

@dataclass
class Run:
    name: str
    status: str
    conclusion: str
    branch: str
    url: str
    created: str
    title: str = ""


class GitHub:
    def __init__(self, token: str, session=None):
        self.token = token
        self.http = session or requests.Session()

    def _call(self, method: str, path: str, **kw):
        headers = {"Authorization": f"Bearer {self.token}", "Accept": "application/vnd.github+json",
                   "X-GitHub-Api-Version": "2022-11-28"}
        try:
            r = self.http.request(method, GITHUB_API + path, headers=headers, timeout=20, **kw)
        except requests.RequestException as e:
            raise GitError(f"Sem conexão com o GitHub ({type(e).__name__}).") from None
        if r.status_code >= 400:
            try:
                data = r.json()
            except ValueError:
                data = {}
            detail = data.get("message", "")
            errors = "; ".join(e.get("message", "") or e.get("code", "") for e in data.get("errors", [])
                               if isinstance(e, dict))
            if r.status_code == 401:
                raise GitError("Token do GitHub inválido ou expirado. Crie outro e salve de novo.")
            if r.status_code == 403:
                raise GitError(f"O GitHub negou a operação: {detail}. O token precisa das permissões "
                               "'repo' e 'workflow'.")
            if r.status_code == 404:
                raise GitError("Não encontrado no GitHub (ou o token não tem acesso a este repositório).")
            raise GitError(f"GitHub: {detail}{' — ' + errors if errors else ''}")
        return r.json() if r.content else {}

    def user(self) -> dict:
        return self._call("GET", "/user")

    def commit_email(self) -> str:
        u = self.user()
        return u.get("email") or f"{u['id']}+{u['login']}@users.noreply.github.com"

    def repos(self, limit: int = 50) -> list[dict]:
        return self._call("GET", "/user/repos", params={"sort": "updated", "per_page": limit})

    def create_repo(self, name: str, private: bool = True, description: str = "") -> dict:
        return self._call("POST", "/user/repos", json={"name": name, "private": private,
                                                      "description": description, "auto_init": False})

    def default_branch(self, owner: str, repo: str) -> str:
        return self._call("GET", f"/repos/{owner}/{repo}").get("default_branch", "main")

    def create_pr(self, owner: str, repo: str, head: str, base: str, title: str, body: str = "") -> str:
        data = self._call("POST", f"/repos/{owner}/{repo}/pulls",
                          json={"head": head, "base": base, "title": title, "body": body})
        return data["html_url"]

    def runs(self, owner: str, repo: str, limit: int = 15) -> list[Run]:
        data = self._call("GET", f"/repos/{owner}/{repo}/actions/runs", params={"per_page": limit})
        return [Run(r.get("name", ""), r.get("status", ""), r.get("conclusion") or "", r.get("head_branch", ""),
                    r.get("html_url", ""), (r.get("created_at") or "")[:16].replace("T", " "),
                    r.get("display_title", "")) for r in data.get("workflow_runs", [])]
