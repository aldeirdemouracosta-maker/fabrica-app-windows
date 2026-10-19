"""Writable state is independent from installed application resources."""
import os
from pathlib import Path


def data_root() -> Path:
    override = os.environ.get("FABRICA_HOME")
    if override:
        return Path(override).expanduser().resolve()
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local")) / "FabricaApp"
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "fabrica-app"
