"""Onde o Fábrica guarda configurações, logs e projetos importados.

Tudo fica numa única pasta de dados (``data_root()``), igual para a janela e o terminal:

Linux:         ~/.local/share/fabrica-app   (config/, logs/, workspace/, support/)
Windows:       %LOCALAPPDATA%\\FabricaApp
Modo portátil: variável FABRICA_HOME=<pasta> coloca tudo dentro dela.

Antes as configurações ficavam em ``<código>/config`` e ``<código>/logs``. Na primeira
execução os arquivos de lá são copiados para o novo local (nada é apagado).
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import os
import shutil

APP_DIR_NAME = "fabrica-app"
MIGRATION_MARKER = ".migrado-de-config-antigo"
STATE_DIRS = ("config", "logs")


def _data_root(env, home: Path) -> Path:
    override = env.get("FABRICA_HOME")
    if override:
        return Path(override).expanduser().resolve()
    if os.name == "nt":
        return Path(env.get("LOCALAPPDATA") or home / "AppData" / "Local") / "FabricaApp"
    return Path(env.get("XDG_DATA_HOME") or home / ".local" / "share") / APP_DIR_NAME


def data_root() -> Path:
    return _data_root(os.environ, Path.home())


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
    base = _data_root(env, home)
    return AppPaths(config_dir=base / "config", data_dir=base)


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


def migrate_legacy_state(app_root: Path, home: Path) -> list[str]:
    """Versões antigas gravavam config/ e logs/ dentro da pasta do programa. Copia o que
    ainda não existe na pasta de dados (uma vez; nada é apagado) para que a janela e o
    terminal usem as mesmas configurações."""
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
