"""
Busca de "peças" (componentes open source) em forjas de código do mundo todo,
organizadas por perfil de uso:

| Perfil                 | Plataformas                                  | Motivação                                   |
|------------------------|----------------------------------------------|---------------------------------------------|
| Global / Enterprise    | GitHub, GitLab, Bitbucket, Azure Repos       | ecossistema amplo, CI/CD maduro             |
| Eurásia / Soberania    | Gitee (China), GitVerse (Rússia), Dooray!    | soberania de dados, regulamentação local    |
| Comunidade / FOSS      | Codeberg, Forgejo, Sourcehut                 | privacidade, descentralização               |
| Self-hosted / Leve     | Gitea, Forgejo, OneDev, Gogs                 | baixo consumo, autonomia de infraestrutura  |

Onde a plataforma tem API pública de busca, o app consulta direto; nas demais,
oferece o link da busca para abrir no navegador.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable
from urllib.parse import quote_plus

import requests

TIMEOUT = 12


@dataclass
class Repo:
    forge: str
    name: str
    url: str
    description: str = ""
    stars: int | None = None
    license: str | None = None
    updated: str | None = None


@dataclass
class Forge:
    name: str
    profile: str
    search: Callable[[str, int, object], list[Repo]] | None = None   # None = só link
    web_search: str | None = None   # modelo de URL com {q}
    note: str = ""


def _github(q, n, http):
    r = http.get("https://api.github.com/search/repositories",
                 params={"q": q, "sort": "stars", "order": "desc", "per_page": n},
                 headers={"Accept": "application/vnd.github+json"}, timeout=TIMEOUT)
    r.raise_for_status()
    return [Repo("GitHub", i["full_name"], i["html_url"], i.get("description") or "",
                 i.get("stargazers_count"), (i.get("license") or {}).get("spdx_id"), (i.get("pushed_at") or "")[:10])
            for i in r.json().get("items", [])]


def _gitlab(q, n, http):
    r = http.get("https://gitlab.com/api/v4/projects",
                 params={"search": q, "order_by": "star_count", "sort": "desc", "per_page": n}, timeout=TIMEOUT)
    r.raise_for_status()
    return [Repo("GitLab", p["name_with_namespace"], p["web_url"], (p.get("description") or "").strip(),
                 p.get("star_count"), None, (p.get("last_activity_at") or "")[:10]) for p in r.json()]


def gitea_like(base_url: str, label: str):
    """Gitea, Forgejo (Codeberg) e Gogs usam a mesma API de busca."""
    base = base_url.rstrip("/")

    def search(q, n, http):
        r = http.get(f"{base}/api/v1/repos/search",
                     params={"q": q, "limit": n, "sort": "stars", "order": "desc"}, timeout=TIMEOUT)
        r.raise_for_status()
        data = r.json()
        items = data.get("data", []) if isinstance(data, dict) else data
        return [Repo(label, i.get("full_name", ""), i.get("html_url", ""), i.get("description") or "",
                     i.get("stars_count"), None, (i.get("updated_at") or "")[:10]) for i in items]
    return search


def _gitee(q, n, http):
    r = http.get("https://gitee.com/api/v5/search/repositories",
                 params={"q": q, "per_page": n, "sort": "stars_count", "order": "desc"}, timeout=TIMEOUT)
    r.raise_for_status()
    return [Repo("Gitee", i.get("full_name", ""), i.get("html_url", ""), i.get("description") or "",
                 i.get("stargazers_count"), i.get("license"), (i.get("pushed_at") or "")[:10]) for i in r.json()]


PROFILES = {
    "Global / Enterprise": "Integração de mercado, ecossistema amplo, CI/CD maduro",
    "Eurásia / Soberania": "Soberania de dados, isolamento de rede, regulamentação local",
    "Comunidade / FOSS": "Privacidade, descentralização, sem rastreamento comercial",
    "Self-hosted / Leve": "Baixo consumo de hardware, autonomia total da infraestrutura",
}

FORGES = [
    Forge("GitHub", "Global / Enterprise", _github, "https://github.com/search?q={q}&type=repositories",
          "API sem chave: ~10 buscas por minuto."),
    Forge("GitLab", "Global / Enterprise", _gitlab, "https://gitlab.com/explore/projects?name={q}"),
    Forge("Bitbucket", "Global / Enterprise", None, "https://www.google.com/search?q=site%3Abitbucket.org+{q}",
          "Sem busca pública de repositórios; usa busca na web."),
    Forge("Azure Repos", "Global / Enterprise", None, None,
          "Repositórios corporativos privados; não há catálogo público."),
    Forge("Gitee", "Eurásia / Soberania", _gitee, "https://search.gitee.com/?q={q}&type=repository"),
    Forge("GitVerse", "Eurásia / Soberania", None, "https://gitverse.ru/search?q={q}"),
    Forge("Dooray!", "Eurásia / Soberania", None, None,
          "Plataforma corporativa (NHN, Coreia); sem catálogo público."),
    Forge("Codeberg", "Comunidade / FOSS", gitea_like("https://codeberg.org", "Codeberg"),
          "https://codeberg.org/explore/repos?q={q}"),
    Forge("Sourcehut", "Comunidade / FOSS", None, "https://sr.ht/projects?search={q}"),
    Forge("Forgejo / Gitea / Gogs (servidor próprio)", "Self-hosted / Leve", None, None,
          "Informe o endereço do seu servidor para buscar nele."),
    Forge("OneDev", "Self-hosted / Leve", None, None, "Servidor próprio; use a busca da sua instância."),
]


def search(forge: Forge, query: str, limit: int = 8, session=None, self_hosted_url: str | None = None) -> list[Repo]:
    http = session or requests
    fn = forge.search
    if fn is None and self_hosted_url and forge.profile == "Self-hosted / Leve" and forge.name.startswith("Forgejo"):
        fn = gitea_like(self_hosted_url, "Servidor próprio")
    if fn is None:
        return []
    return fn(query, limit, http)


def web_link(forge: Forge, query: str) -> str | None:
    return forge.web_search.format(q=quote_plus(query)) if forge.web_search else None


def suggest_query(stack: str, extra: str = "") -> str:
    """Palavras-chave iniciais a partir do tipo de projeto (o usuário pode editar)."""
    words = [w.strip().lower() for w in stack.replace("/", " ").split() if len(w.strip()) > 1]
    words = [w for w in words if w not in {"desconhecido", "(maven)", "(gradle)"}]
    base = " ".join(dict.fromkeys(words)) or "app"
    return f"{base} {extra}".strip()
