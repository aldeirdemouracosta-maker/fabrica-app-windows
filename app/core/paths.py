"""Onde o Fábrica guarda configurações, logs e projetos importados.

Linux (XDG):   ~/.config/fabrica           (configurações)
               ~/.local/share/fabrica      (logs/, workspace/, support/)
Windows:       %APPDATA%\\Fabrica\\config e %LOCALAPPDATA%\\Fabrica
Modo portátil: variável FABRICA_HOME=<pasta> coloca tudo dentro dela.

Antes as configurações ficavam em ``<código>/config``. Na primeira execução
os arquivos de lá são copiados para o novo local (nada é apagado).
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import os
import shutil

APP_DIR_NAME = "fabrica"
MIGRATION_MARKER = ".migrado-de-config-antigo"


@dataclass(frozen=True)
class AppPaths:
    config_dir: Path
    data_dir: Path

    @property
    def logs_dir(self) -> Path:
        return self.data_dir / "logs"

    @property
    def workspace_dir(self) -> Path:
        return self.data_dir / "workspace"

    @property
    def support_dir(self) -> Path:
        return self.data_dir / "support"

    def config(self, name: str) -> Path:
        return self.config_dir / name

    def ensure(self) -> "AppPaths":
        for d in (self.config_dir, self.data_dir, self.logs_dir, self.workspace_dir):
            d.mkdir(parents=True, exist_ok=True)
        return self


def default_paths(env: dict | None = None) -> AppPaths:
    env = os.environ if env is None else env
    home = Path(env.get("HOME") or Path.home())

    portable = env.get("FABRICA_HOME")
    if portable:
        base = Path(portable).expanduser()
        return AppPaths(config_dir=base / "config", data_dir=base / "data")

    if os.name == "nt":
        appdata = Path(env.get("APPDATA") or home / "AppData" / "Roaming")
        local = Path(env.get("LOCALAPPDATA") or home / "AppData" / "Local")
        return AppPaths(config_dir=appdata / "Fabrica" / "config", data_dir=local / "Fabrica")

    config_home = Path(env.get("XDG_CONFIG_HOME") or home / ".config")
    data_home = Path(env.get("XDG_DATA_HOME") or home / ".local" / "share")
    return AppPaths(config_dir=config_home / APP_DIR_NAME, data_dir=data_home / APP_DIR_NAME)


def migrate_legacy_config(legacy_config_dir: Path, paths: AppPaths) -> list[str]:
    """Copia ``*.json``/``*.bak`` da pasta antiga, sem sobrescrever nem apagar.

    Executa uma única vez (marcador no novo diretório). Retorna os nomes copiados.
    """
    legacy = Path(legacy_config_dir)
    marker = paths.config_dir / MIGRATION_MARKER
    if marker.exists() or not legacy.is_dir():
        return []
    if legacy.resolve() == paths.config_dir.resolve():
        return []

    paths.config_dir.mkdir(parents=True, exist_ok=True)
    copied = []
    for src in sorted(legacy.iterdir()):
        if not src.is_file() or src.suffix not in {".json", ".bak"}:
            continue
        if src.name == "app.json":  # arquivo de exemplo antigo, não é usado
            continue
        dst = paths.config_dir / src.name
        if dst.exists():
            continue
        shutil.copy2(src, dst)
        copied.append(src.name)
    marker.write_text(f"Migrado de {legacy}\n", encoding="utf-8")
    return copied
