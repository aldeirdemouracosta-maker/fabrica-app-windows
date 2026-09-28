
from __future__ import annotations

from dataclasses import dataclass
import requests


@dataclass
class UpdateInfo:
    current_version: str
    latest_version: str | None
    available: bool
    release_url: str | None
    error: str | None = None


def _version_tuple(v: str):
    parts = []
    for token in v.lstrip("vV").replace("-alpha", "").replace("-beta", "").split("."):
        try:
            parts.append(int(token))
        except ValueError:
            parts.append(0)
    return tuple(parts)


class UpdateChecker:
    def __init__(self, current_version: str, releases_api: str | None = None):
        self.current_version = current_version
        self.releases_api = releases_api

    def check(self) -> UpdateInfo:
        if not self.releases_api:
            return UpdateInfo(
                current_version=self.current_version,
                latest_version=None,
                available=False,
                release_url=None,
                error="Endpoint de atualização não configurado."
            )

        try:
            r = requests.get(self.releases_api, timeout=6)
            r.raise_for_status()
            data = r.json()
            latest = str(data.get("tag_name") or data.get("version") or "").strip()
            url = data.get("html_url") or data.get("url")
            available = bool(latest) and _version_tuple(latest) > _version_tuple(self.current_version)
            return UpdateInfo(
                current_version=self.current_version,
                latest_version=latest or None,
                available=available,
                release_url=url,
            )
        except Exception as e:
            return UpdateInfo(
                current_version=self.current_version,
                latest_version=None,
                available=False,
                release_url=None,
                error=str(e)
            )
