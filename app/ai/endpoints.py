"""Classify destinations by address, never by whether a password is required."""
import ipaddress
from urllib.parse import urlsplit


def is_local_endpoint(url: str) -> bool:
    try:
        parsed = urlsplit(url)
        if parsed.scheme not in {"http", "https"} or parsed.username or parsed.password:
            return False
        host = (parsed.hostname or "").lower()
        if host == "localhost":
            return True
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def is_external(profile) -> bool:
    return bool(profile.requires_key) or not is_local_endpoint(profile.base_url)
