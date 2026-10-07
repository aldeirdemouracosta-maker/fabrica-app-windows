"""Busca de projetos parecidos no GitHub, GitLab e Codeberg.

1. Um resumo local do projeto (README, manifestos, dependências) vai para a IA,
   que devolve uma descrição curta e palavras-chave em inglês.
2. Só as palavras-chave são enviadas às buscas públicas (nunca o código).
3. Resultados de todas as fontes são unidos e ordenados por relevância
   (palavras-chave no nome/descrição, estrelas e atividade recente).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
import math
import re

import requests

from app.agent.proposal import ProposalError, extract_json_object
from app.history.checkpoints import SKIP_DIRS
from app.update.dependencies import parse_manifests

TIMEOUT = 15
PER_SOURCE = 10

KEYWORDS_SCHEMA = {
    "type": "object",
    "properties": {
        "description": {"type": "string"},
        "keywords": {"type": "array", "items": {"type": "string"}},
        "language": {"type": "string"},
    },
    "required": ["description", "keywords"],
}


@dataclass
class ProjectProfile:
    description: str
    keywords: list[str]
    language: str = ""
    from_ai: bool = False


@dataclass
class SimilarRepo:
    source: str
    name: str
    url: str
    description: str = ""
    stars: int = 0
    license: str = ""
    updated: str = ""
    language: str = ""
    score: float = 0.0


@dataclass
class SimilarResult:
    profile: ProjectProfile
    repos: list[SimilarRepo] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


# ----- descrição do projeto -----

LANG_BY_MANIFEST = {"PyPI": "Python", "npm": "JavaScript", "crates.io": "Rust", "Go": "Go"}


def project_digest(root: Path, max_chars: int = 4000) -> str:
    """Texto curto que descreve o projeto (só metadados e README, sem código-fonte)."""
    root = Path(root).resolve()
    parts = [f"Nome da pasta: {root.name}"]
    for name in ("README.md", "README.rst", "README.txt", "README"):
        p = root / name
        if p.is_file():
            parts.append("README:\n" + p.read_text(encoding="utf-8", errors="replace")[:2500])
            break
    deps = parse_manifests(root)
    if deps:
        parts.append("Dependências: " + ", ".join(sorted({d.name for d in deps})[:40]))
    top = sorted(p.name + ("/" if p.is_dir() else "") for p in root.iterdir()
                 if p.name not in SKIP_DIRS and not p.name.startswith("."))[:40]
    parts.append("Arquivos na raiz: " + ", ".join(top))
    return "\n\n".join(parts)[:max_chars]


def fallback_profile(root: Path) -> ProjectProfile:
    """Sem IA: palavras-chave a partir do nome da pasta e das dependências."""
    root = Path(root).resolve()
    deps = parse_manifests(root)
    words = [w for w in re.split(r"[^A-Za-z0-9]+", root.name.lower()) if len(w) > 2]
    words += [d.name.lower() for d in deps if d.name.lower() not in {"pytest", "requests"}][:4]
    language = ""
    if deps:
        counts = {}
        for d in deps:
            counts[d.ecosystem] = counts.get(d.ecosystem, 0) + 1
        language = LANG_BY_MANIFEST.get(max(counts, key=counts.get), "")
    return ProjectProfile(root.name, _clean_keywords(words), language, from_ai=False)


def _clean_keywords(words) -> list[str]:
    out = []
    for w in words:
        w = re.sub(r"[^\w .+#-]", "", str(w)).strip().lower()
        if w and w not in out and len(w) <= 40:
            out.append(w)
    return out[:6]


def profile_with_ai(root: Path, ai_chat) -> ProjectProfile:
    """``ai_chat(prompt, schema)`` -> texto JSON. Usa o fallback se a IA falhar."""
    prompt = (
        "Descreva o projeto de software abaixo para encontrar projetos parecidos no GitHub. "
        "Responda SOMENTE um JSON: {\"description\": \"uma frase em português\", "
        "\"keywords\": [\"3 a 6 palavras-chave curtas em INGLÊS, do mais específico ao mais geral\"], "
        "\"language\": \"linguagem principal (ex.: Python)\"}.\n\n" + project_digest(root)
    )
    try:
        data = extract_json_object(ai_chat(prompt, KEYWORDS_SCHEMA))
        keywords = _clean_keywords(data.get("keywords") or [])
        if not keywords:
            raise ProposalError("sem palavras-chave")
        return ProjectProfile(str(data.get("description") or "").strip(), keywords,
                              str(data.get("language") or "").strip(), from_ai=True)
    except Exception:
        return fallback_profile(root)


# ----- buscas -----

def _queries(keywords: list[str]) -> list[str]:
    out = []
    for q in (" ".join(keywords[:3]), " ".join(keywords[:2]), keywords[0] if keywords else ""):
        if q and q not in out:
            out.append(q)
    return out


def search_github(profile: ProjectProfile, session=requests, token: str | None = None) -> list[SimilarRepo]:
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "Fabrica-App"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    found = {}
    for q in _queries(profile.keywords):
        query = q + (f" language:{profile.language}" if profile.language else "")
        r = session.get("https://api.github.com/search/repositories",
                        params={"q": query, "sort": "stars", "order": "desc", "per_page": PER_SOURCE},
                        headers=headers, timeout=TIMEOUT)
        r.raise_for_status()
        for it in r.json().get("items", []):
            found.setdefault(it["html_url"], SimilarRepo(
                "GitHub", it["full_name"], it["html_url"], it.get("description") or "",
                int(it.get("stargazers_count") or 0), ((it.get("license") or {}).get("spdx_id") or ""),
                it.get("pushed_at") or "", it.get("language") or ""))
        if len(found) >= PER_SOURCE:
            break
    return list(found.values())


def search_gitlab(profile: ProjectProfile, session=requests) -> list[SimilarRepo]:
    found = {}
    for q in _queries(profile.keywords):
        r = session.get("https://gitlab.com/api/v4/projects",
                        params={"search": q, "order_by": "star_count", "sort": "desc",
                                "per_page": PER_SOURCE, "simple": "true"},
                        timeout=TIMEOUT, headers={"User-Agent": "Fabrica-App"})
        r.raise_for_status()
        for it in r.json():
            found.setdefault(it["web_url"], SimilarRepo(
                "GitLab", it.get("path_with_namespace", ""), it["web_url"], it.get("description") or "",
                int(it.get("star_count") or 0), "", it.get("last_activity_at") or ""))
        if len(found) >= PER_SOURCE:
            break
    return list(found.values())


def search_codeberg(profile: ProjectProfile, session=requests) -> list[SimilarRepo]:
    found = {}
    for q in _queries(profile.keywords):
        r = session.get("https://codeberg.org/api/v1/repos/search",
                        params={"q": q, "sort": "stars", "order": "desc", "limit": PER_SOURCE},
                        timeout=TIMEOUT, headers={"User-Agent": "Fabrica-App"})
        r.raise_for_status()
        for it in r.json().get("data", []):
            licenses = it.get("licenses") or []
            found.setdefault(it["html_url"], SimilarRepo(
                "Codeberg", it.get("full_name", ""), it["html_url"], it.get("description") or "",
                int(it.get("stars_count") or 0), ", ".join(licenses) if isinstance(licenses, list) else "",
                it.get("updated_at") or "", it.get("language") or ""))
        if len(found) >= PER_SOURCE:
            break
    return list(found.values())


def relevance(repo: SimilarRepo, keywords: list[str], now: datetime | None = None) -> float:
    text = f"{repo.name} {repo.description}".lower()
    score = sum(3.0 for k in keywords if k in text)
    score += math.log10(repo.stars + 1)
    try:
        updated = datetime.fromisoformat(repo.updated.replace("Z", "+00:00"))
        age_days = ((now or datetime.now(timezone.utc)) - updated).days
        score += 1.0 if age_days <= 365 else (-1.0 if age_days > 3 * 365 else 0.0)
    except (ValueError, TypeError):
        pass
    return round(score, 2)


def find_similar(root: Path, ai_chat=None, session=requests, github_token: str | None = None,
                 limit: int = 20) -> SimilarResult:
    profile = profile_with_ai(root, ai_chat) if ai_chat else fallback_profile(root)
    result = SimilarResult(profile)
    if not profile.keywords:
        result.errors.append("Não foi possível gerar palavras-chave para o projeto.")
        return result
    repos = {}
    for name, fn in (("GitHub", lambda: search_github(profile, session, github_token)),
                     ("GitLab", lambda: search_gitlab(profile, session)),
                     ("Codeberg", lambda: search_codeberg(profile, session))):
        try:
            for repo in fn():
                repos.setdefault(repo.url.rstrip("/").lower(), repo)
        except requests.HTTPError as e:
            code = getattr(e.response, "status_code", "?")
            hint = (" (limite de buscas ou rede bloqueada; tente mais tarde ou configure um token)"
                    if code in (403, 429) else "")
            result.errors.append(f"{name}: HTTP {code}{hint}")
        except (requests.RequestException, ValueError, KeyError) as e:
            result.errors.append(f"{name}: indisponível ({e.__class__.__name__})")
    for repo in repos.values():
        repo.score = relevance(repo, profile.keywords)
    result.repos = sorted(repos.values(), key=lambda r: r.score, reverse=True)[:limit]
    return result


def github_token():
    try:
        from app.ai.secrets import SecretStore
        return SecretStore().get("github")
    except Exception:
        return None


def comment_prompt(result: SimilarResult) -> str:
    lines = [f"- {r.name} ({r.source}, ★{r.stars}, licença {r.license or '?'}, "
             f"atualizado {r.updated[:10] or '?'}): {r.description[:200]}" for r in result.repos[:10]]
    return (
        f"Meu projeto: {result.profile.description}\n"
        f"Palavras-chave: {', '.join(result.profile.keywords)}\n\n"
        "Projetos públicos encontrados:\n" + "\n".join(lines) + "\n\n"
        "Em português e de forma objetiva (no máximo 12 linhas): quais destes valem a pena "
        "estudar, reaproveitar como biblioteca ou usar como referência, e por quê? "
        "Considere a licença (compatibilidade para reaproveitar código) e se o projeto está ativo. "
        "Não invente informações além das listadas."
    )


def safe_url_for_browser(url: str) -> str:
    return url if url.startswith("https://") else ""

