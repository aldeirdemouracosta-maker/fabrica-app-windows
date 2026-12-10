"""Repositórios acompanhados: avisa sobre versões (tags) e commits novos.

Usa ``git ls-remote`` (qualquer servidor git, sem cadastro). Para notas de
versão consulta a API de GitHub, GitLab ou Gitea/Codeberg quando reconhece o
endereço. Um token do GitHub é opcional (cofre do sistema, chave "github").
"""
from __future__ import annotations

from dataclasses import dataclass, asdict, field
from pathlib import Path
import re
import shutil
import subprocess
from urllib.parse import quote, urlparse

import requests

from app.core.atomic_json import AtomicJSONStore
from app.update.versions import version_key

DEFAULT_REPOS = [{"name": "llama.cpp", "url": "https://github.com/ggml-org/llama.cpp"}]
TIMEOUT = 15


@dataclass
class WatchedRepo:
    name: str
    url: str
    seen_tag: str = ""
    seen_head: str = ""


@dataclass
class RepoStatus:
    repo: WatchedRepo
    latest_tag: str = ""
    head: str = ""
    release_title: str = ""
    release_notes: str = ""
    release_url: str = ""
    error: str = ""
    notes: list[str] = field(default_factory=list)

    @property
    def new_tag(self) -> bool:
        return bool(self.latest_tag and self.latest_tag != self.repo.seen_tag)

    @property
    def new_commits(self) -> bool:
        return bool(self.head and self.head != self.repo.seen_head)


class WatchedRepoStore:
    def __init__(self, path: Path):
        self.store = AtomicJSONStore(Path(path))
        if not Path(path).exists():
            self.store.save({"repos": DEFAULT_REPOS})

    def list(self) -> list[WatchedRepo]:
        out = []
        for item in self.store.load({"repos": []}).get("repos", []):
            try:
                out.append(WatchedRepo(**{k: item.get(k, "") for k in ("name", "url", "seen_tag", "seen_head")}))
            except TypeError:
                continue
        return out

    def _save(self, repos):
        self.store.save({"repos": [asdict(r) for r in repos]})

    def add(self, url: str, name: str = "") -> WatchedRepo:
        url = url.strip()
        if not re.match(r"^(https?://|git@|ssh://)", url):
            raise ValueError("Informe a URL do repositório (https://... ou git@...).")
        repos = self.list()
        if any(r.url.rstrip("/") == url.rstrip("/") for r in repos):
            raise ValueError("Este repositório já está na lista.")
        repo = WatchedRepo(name or url.rstrip("/").split("/")[-1].removesuffix(".git"), url)
        self._save(repos + [repo])
        return repo

    def remove(self, url: str):
        self._save([r for r in self.list() if r.url != url])

    def mark_seen(self, url: str, tag: str, head: str):
        repos = self.list()
        for r in repos:
            if r.url == url:
                r.seen_tag, r.seen_head = tag or r.seen_tag, head or r.seen_head
        self._save(repos)


def _ls_remote(url: str, flags=(), refs=()) -> str:
    git = shutil.which("git")
    if not git:
        raise RuntimeError("git não está instalado.")
    cp = subprocess.run([git, "ls-remote", *flags, url, *refs], capture_output=True, text=True,
                        timeout=TIMEOUT * 4, env={"GIT_TERMINAL_PROMPT": "0", "PATH": _path()})
    if cp.returncode != 0:
        lines = [l for l in cp.stderr.splitlines() if l.strip()]
        raise RuntimeError(lines[-1] if lines else "git ls-remote falhou")
    return cp.stdout


def _path():
    import os
    return os.environ.get("PATH", "/usr/bin:/bin")


def latest_tag_from_ls_remote(output: str) -> str:
    tags = []
    for line in output.splitlines():
        parts = line.split("\t")
        if len(parts) == 2 and parts[1].startswith("refs/tags/"):
            tags.append(parts[1][len("refs/tags/"):])
    return max(tags, key=version_key) if tags else ""


def _release_api(url: str):
    """(endpoint, extrator) da última release para hosts conhecidos."""
    p = urlparse(url if "://" in url else "https://" + url.split("@", 1)[-1].replace(":", "/", 1))
    path = p.path.strip("/").removesuffix(".git")
    host = p.netloc.lower()
    if host == "github.com":
        return f"https://api.github.com/repos/{path}/releases/latest", lambda d: d
    if host == "gitlab.com":
        return (f"https://gitlab.com/api/v4/projects/{quote(path, safe='')}/releases?per_page=1",
                lambda d: d[0] if d else None)
    if host in ("codeberg.org", "gitea.com"):
        return f"https://{host}/api/v1/repos/{path}/releases?limit=1", lambda d: d[0] if d else None
    return None, None


def _github_token():
    try:
        from app.ai.secrets import SecretStore
        return SecretStore().get("github")
    except Exception:
        return None


def check_repo(repo: WatchedRepo, session=requests) -> RepoStatus:
    st = RepoStatus(repo)
    try:
        st.latest_tag = latest_tag_from_ls_remote(_ls_remote(repo.url, flags=("--tags", "--refs")))
        head = _ls_remote(repo.url, refs=("HEAD",)).split("\t", 1)[0].strip()
        st.head = head[:12]
    except (RuntimeError, subprocess.TimeoutExpired) as e:
        st.error = str(e)
        return st
    endpoint, extract = _release_api(repo.url)
    if endpoint:
        headers = {"User-Agent": "Fabrica-App"}
        token = _github_token() if "api.github.com" in endpoint else None
        if token:
            headers["Authorization"] = f"Bearer {token}"
        try:
            r = session.get(endpoint, headers=headers, timeout=TIMEOUT)
            if r.ok:
                rel = extract(r.json()) or {}
                st.release_title = rel.get("name") or rel.get("tag_name") or ""
                st.release_notes = (rel.get("body") or rel.get("description") or "")[:6000]
                st.release_url = rel.get("html_url") or (rel.get("_links") or {}).get("self", "")
            elif r.status_code == 403:
                st.notes.append("A API recusou as notas de versão (403): limite de 60 consultas/h sem token ou rede bloqueada.")
        except (requests.RequestException, ValueError):
            st.notes.append("Notas de versão indisponíveis.")
    return st
