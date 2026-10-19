"""Walk source trees without traversing virtual environments or filesystem links."""
import os
from pathlib import Path

SKIP_DIRS = {".git", ".venv", "venv", "env", "node_modules", "__pycache__",
             ".idea", ".vscode", "dist", "build", ".fabrica", ".pytest_cache"}


def ignored_directory(name: str) -> bool:
    name = name.lower()
    return (name in SKIP_DIRS or name.startswith((".venv", "venv-", "venv_", "pytest-cache-files-")))


def traversable_directory(path: Path) -> bool:
    if ignored_directory(path.name):
        return False
    try:
        return not (path.is_symlink() or
                    (hasattr(path, "is_junction") and path.is_junction()) or
                    (path / "pyvenv.cfg").is_file())
    except OSError:
        return False


def iter_project_files(root: Path):
    for base, directories, names in os.walk(root, topdown=True, followlinks=False):
        directories[:] = [name for name in directories if traversable_directory(Path(base) / name)]
        for name in names:
            path = Path(base) / name
            try:
                if not path.is_symlink() and path.is_file():
                    yield path
            except OSError:
                # Broken WSL reparse points and unreadable entries must not abort the analysis.
                continue
