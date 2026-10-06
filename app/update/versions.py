"""Comparação simples de versões (sem dependências externas).

Cobre os formatos comuns: 1.2.3, v1.2.3, 2.0.0rc1, b6700 (tags do llama.cpp).
Pré-lançamentos (a, b, rc, alpha, beta, dev, pre) ficam abaixo da versão final.
"""
from __future__ import annotations

import re

_PRE = re.compile(r"(a|b|rc|alpha|beta|dev|pre|preview)", re.I)


def version_key(v: str) -> tuple:
    """Chave ordenável: (parte numérica, é_final, número do pré-lançamento)."""
    raw = (v or "").strip().lstrip("vV=^~<>! ")
    m = re.match(r"^[A-Za-z]+(\d+)$", raw)  # ex.: b6700
    if m:
        return (int(m.group(1)), 0, 0, 0), 1, 0
    raw = raw.split("+")[0]
    head = re.match(r"^\d+(?:\.\d+)*", raw)
    nums = [int(x) for x in head.group(0).split(".")[:4]] if head else []
    rest = raw[head.end():] if head else raw
    is_final = 0 if (_PRE.search(rest) or rest.startswith("-")) else 1
    pre = re.search(r"(\d+)", rest)
    pre_num = int(pre.group(1)) if (pre and not is_final) else 0
    return tuple(nums) + (0,) * (4 - len(nums)), is_final, pre_num


def is_newer(candidate: str, current: str) -> bool:
    try:
        return version_key(candidate) > version_key(current)
    except Exception:
        return False


def is_prerelease(v: str) -> bool:
    return version_key(v)[1] == 0
