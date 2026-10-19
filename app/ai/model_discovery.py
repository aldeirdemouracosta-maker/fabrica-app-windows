
from __future__ import annotations

from dataclasses import dataclass
import requests


@dataclass
class ModelInfo:
    id: str
    name: str
    provider: str
    size: int | None = None
    details: dict | None = None


class ModelDiscovery:
    def __init__(self, timeout_s: int = 6):
        self.timeout_s = timeout_s

    def discover(self, profile, headers: dict | None = None) -> list[ModelInfo]:
        if profile.provider == "ollama":
            return self._discover_ollama(profile)
        if profile.provider in {"openai_compatible", "anthropic"}:
            return self._discover_openai_compatible(profile, headers or {})
        return []

    def _discover_ollama(self, profile):
        r = requests.get(f"{profile.base_url}/api/tags", timeout=self.timeout_s, allow_redirects=False)
        r.raise_for_status()
        data = r.json()
        out = []
        for item in data.get("models", []):
            mid = item.get("name") or item.get("model")
            if not mid:
                continue
            out.append(ModelInfo(
                id=mid,
                name=mid,
                provider="ollama",
                size=item.get("size"),
                details=item.get("details") or {},
            ))
        return out

    def _discover_openai_compatible(self, profile, headers):
        r = requests.get(
            f"{profile.base_url}/models",
            headers=headers,
            timeout=self.timeout_s,
            allow_redirects=False,
        )
        r.raise_for_status()
        data = r.json()
        items = data.get("data", [])
        out = []
        for item in items:
            if isinstance(item, str):
                mid = item
                details = {}
            else:
                mid = item.get("id") or item.get("name")
                details = dict(item)
            if not mid:
                continue
            out.append(ModelInfo(
                id=mid,
                name=mid,
                provider="openai_compatible",
                details=details,
            ))
        return out
