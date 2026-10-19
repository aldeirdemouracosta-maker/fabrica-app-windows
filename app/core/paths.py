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


STATE_DIRS = ("config", "logs")


def migrate_legacy_state(app_root: Path, home: Path) -> list[str]:
    """Versões antigas gravavam config/ e logs/ dentro da pasta do programa. Copia o que
    ainda não existe na pasta de dados (uma vez; nada é apagado) para que a janela e o
    terminal usem as mesmas configurações."""
    import shutil
    app_root, home = Path(app_root).resolve(), Path(home).resolve()
    if app_root == home:
        return []
    copied = []
    for folder in STATE_DIRS:
        source = app_root / folder
        if not source.is_dir():
            continue
        for item in sorted(source.glob("*.json")):
            target = home / folder / item.name
            if target.exists():
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item, target)
            copied.append(f"{folder}/{item.name}")
    return copied
