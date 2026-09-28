
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class SearchResult:
    start: int
    end: int


def find_all(text: str, needle: str, case_sensitive: bool = False) -> list[SearchResult]:
    if not needle:
        return []

    hay = text if case_sensitive else text.lower()
    ndl = needle if case_sensitive else needle.lower()

    out = []
    pos = 0
    while True:
        idx = hay.find(ndl, pos)
        if idx < 0:
            break
        out.append(SearchResult(idx, idx + len(ndl)))
        pos = idx + max(1, len(ndl))
    return out
