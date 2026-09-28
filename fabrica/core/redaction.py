"""Mascara segredos (chaves, tokens, senhas) antes que saiam do computador."""

from __future__ import annotations

import re

_PATTERNS = [
    re.compile(r"-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----[\s\S]*?-----END (?:[A-Z]+ )?PRIVATE KEY-----"),
    re.compile(r"\bsk-(?:ant-)?[A-Za-z0-9_\-]{16,}"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_\-]{30,}\b"),
    re.compile(r"\bxox[abprs]-[A-Za-z0-9\-]{10,}\b"),
    re.compile(r"\beyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\b"),
    re.compile(r"(?i)\bBearer\s+[A-Za-z0-9_\-\.=]{12,}"),
]
# chave = valor, em .env, JSON, YAML, código...
_ASSIGNMENT = re.compile(
    r"(?i)\b([A-Z0-9_]*(?:api[_-]?key|secret|token|password|passwd|senha)[A-Z0-9_]*)"
    r"(\s*[:=]\s*['\"]?)([^\s'\"]{8,})"
)

MASK = "[SEGREDO OCULTO]"


def redact(text: str) -> tuple[str, int]:
    """Devolve (texto mascarado, quantidade de segredos encontrados)."""
    count = 0

    def sub(pattern, repl, s):
        nonlocal count
        s, n = pattern.subn(repl, s)
        count += n
        return s

    for pattern in _PATTERNS:
        text = sub(pattern, MASK, text)
    text = sub(_ASSIGNMENT, lambda m: f"{m.group(1)}{m.group(2)}{MASK}", text)
    return text, count
