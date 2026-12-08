"""Biblioteca local de skills (SKILL.md) usada como conhecimento opcional do agente.

Offline e determinística: nada é baixado nem executado. As skills são lidas de uma
pasta (padrão: ``knowledge/skills``) e apenas um trecho limitado é injetado no prompt,
para caber em modelos locais pequenos.
"""
from __future__ import annotations
import re
import sys
from dataclasses import dataclass
from pathlib import Path

DEFENSIVE_NOTICE = (
    "CONHECIMENTO DE REFERÊNCIA (use como checklist de revisão do código do PRÓPRIO projeto aberto; "
    "não gere ataques contra sistemas de terceiros e não afirme ter executado testes que não rodaram)."
)

# Palavras-chave (pedido do usuário) -> skill. Complementa a pontuação por nome/descrição.
KEYWORDS = {
    "hunt-sqli": ("sql", "sqli", "injection", "injeção", "query", "orm", "banco"),
    "hunt-ssti": ("template", "ssti", "jinja", "mako", "render"),
    "hunt-deserialization": ("pickle", "deserializ", "yaml.load", "unserialize", "marshal"),
    "hunt-source-leak": ("segredo", "secret", "vazamento", "leak", ".env", "credencial", "token"),
    "hunt-jwt-crypto": ("jwt", "cripto", "crypto", "hash", "senha", "password", "assinatura"),
    "hunt-lfi": ("path", "caminho", "traversal", "lfi", "arquivo", "include", "zip slip"),
}

_FRONT = re.compile(r"\A---\s*\n(.*?)\n---\s*\n?", re.S)


@dataclass(frozen=True)
class Skill:
    name: str
    description: str
    body: str
    path: Path


def default_dir() -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
    return base / "knowledge" / "skills"


def _parse(path: Path) -> Skill | None:
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return None
    meta, body = {}, text
    m = _FRONT.match(text)
    if m:
        body = text[m.end():]
        for line in m.group(1).splitlines():
            key, sep, value = line.partition(":")
            if sep:
                meta[key.strip()] = value.strip().strip('"')
    name = meta.get("name") or path.parent.name
    return Skill(name=name, description=meta.get("description", ""), body=body.strip(), path=path)


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[\wçãõáéíóúâêô.\-]+", text.lower()) if len(w) >= 3}


class SkillLibrary:
    def __init__(self, directory: Path | None = None):
        self.directory = Path(directory) if directory else default_dir()
        self._skills: dict[str, Skill] | None = None

    def skills(self) -> dict[str, Skill]:
        if self._skills is None:
            found = {}
            if self.directory.is_dir():
                for p in sorted(self.directory.glob("*/SKILL.md")):
                    s = _parse(p)
                    if s:
                        found[s.name] = s
            self._skills = found
        return self._skills

    def select(self, request: str, limit: int = 2) -> list[Skill]:
        """Skills mais relevantes ao pedido. Sem correspondência => lista vazia (nada é injetado)."""
        req = request.lower()
        req_words = _words(request)
        scored = []
        for name, skill in self.skills().items():
            score = sum(3 for kw in KEYWORDS.get(name, ()) if kw in req)
            score += len(req_words & _words(name.replace("hunt-", "")))
            if score > 0:
                scored.append((-score, name, skill))
        scored.sort()
        return [s for _, _, s in scored[:limit]]

    def render(self, skills: list[Skill], max_chars_each: int = 5000) -> str:
        if not skills:
            return ""
        parts = [DEFENSIVE_NOTICE]
        for s in skills:
            parts.append(f"\n===== SKILL: {s.name} =====\n{_truncate(s.body, max_chars_each)}")
        return "\n".join(parts) + "\n"


def _truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    cut = text[:limit]
    boundary = cut.rfind("\n\n")
    if boundary > limit // 2:
        cut = cut[:boundary]
    return cut.rstrip() + "\n[... skill truncada para caber no contexto ...]"
