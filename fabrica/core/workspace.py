"""Projetos: importação segura de ZIP, exportação e detecção do tipo de projeto."""

from __future__ import annotations

import os
import stat
import zipfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

MAX_FILES = 20_000
MAX_TOTAL_BYTES = 2 * 1024 ** 3        # 2 GiB descompactado
MAX_RATIO = 200                         # proteção contra "zip bomb"
EXPORT_SKIP = {".git", ".fabrica", ".venv", "venv", "env", "node_modules", "__pycache__",
               ".pytest_cache", ".mypy_cache", "dist", "build", "target", ".idea", ".vs"}

MANIFESTS = {
    "requirements.txt": "Python", "pyproject.toml": "Python", "setup.py": "Python",
    "package.json": "Node.js", "Cargo.toml": "Rust", "go.mod": "Go",
    "pom.xml": "Java (Maven)", "build.gradle": "Java/Kotlin (Gradle)",
    "build.gradle.kts": "Kotlin (Gradle)", "CMakeLists.txt": "C/C++", "composer.json": "PHP",
    "Gemfile": "Ruby", "pubspec.yaml": "Flutter/Dart",
}
EXT_STACK = {".py": "Python", ".js": "JavaScript", ".ts": "TypeScript", ".tsx": "React/TypeScript",
             ".jsx": "React", ".cs": "C#", ".java": "Java", ".kt": "Kotlin", ".rs": "Rust",
             ".go": "Go", ".cpp": "C++", ".c": "C", ".php": "PHP", ".rb": "Ruby",
             ".html": "HTML", ".dart": "Dart"}


class WorkspaceError(RuntimeError):
    pass


def projects_dir() -> Path:
    docs = Path.home() / "Documents"
    base = (docs if docs.exists() else Path.home()) / "Fabrica App" / "Projetos"
    base.mkdir(parents=True, exist_ok=True)
    return base


def _unique(path: Path) -> Path:
    if not path.exists():
        return path
    n = 2
    while (path.parent / f"{path.name}-{n}").exists():
        n += 1
    return path.parent / f"{path.name}-{n}"


def import_zip(zip_path: Path, dest_root: Path | None = None) -> Path:
    """
    Extrai um ZIP numa pasta nova dentro de dest_root e devolve essa pasta.
    Recusa caminhos absolutos, '..' (Zip Slip), links simbólicos e arquivos gigantes.
    Se tudo estiver dentro de uma única pasta, ela vira a raiz do projeto.
    """
    zip_path = Path(zip_path)
    dest_root = Path(dest_root) if dest_root else projects_dir()
    try:
        zf = zipfile.ZipFile(zip_path)
    except (zipfile.BadZipFile, OSError) as e:
        raise WorkspaceError(f"Arquivo ZIP inválido ou corrompido: {e}") from e

    with zf:
        members = [m for m in zf.infolist() if not m.filename.endswith("/")]
        if not members:
            raise WorkspaceError("O ZIP está vazio.")
        if len(members) > MAX_FILES:
            raise WorkspaceError(f"O ZIP tem {len(members)} arquivos (limite {MAX_FILES}).")
        total = sum(m.file_size for m in members)
        if total > MAX_TOTAL_BYTES:
            raise WorkspaceError("O ZIP descompactado passa de 2 GB.")

        parts_list = []
        for m in members:
            name = m.filename.replace("\\", "/")
            pure = PurePosixPath(name)
            if name.startswith("/") or pure.is_absolute() or ".." in pure.parts or ":" in pure.parts[0]:
                raise WorkspaceError(f"Caminho perigoso no ZIP recusado: {m.filename}")
            if stat.S_ISLNK(m.external_attr >> 16):
                raise WorkspaceError(f"Link simbólico no ZIP recusado: {m.filename}")
            if m.compress_size and m.file_size / m.compress_size > MAX_RATIO and m.file_size > 50 * 1024 ** 2:
                raise WorkspaceError(f"Taxa de compressão suspeita em {m.filename}.")
            parts_list.append(pure.parts)

        tops = {p[0] for p in parts_list}
        strip = 1 if len(tops) == 1 and all(len(p) > 1 for p in parts_list) else 0
        name = next(iter(tops)) if strip else zip_path.stem
        target = _unique(dest_root / name)
        target.mkdir(parents=True)
        base = target.resolve()

        for m, parts in zip(members, parts_list):
            rel = parts[strip:]
            out = (base / Path(*rel)).resolve()
            if base not in out.parents:
                raise WorkspaceError(f"Caminho fora do projeto recusado: {m.filename}")
            out.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(m) as src, open(out, "wb") as dst:
                while chunk := src.read(1024 * 1024):
                    dst.write(chunk)
    return target


def export_zip(project_root: Path, dest_zip: Path) -> tuple[Path, int]:
    """Compacta o projeto sem .git, .fabrica, ambientes virtuais e pastas de build."""
    root = Path(project_root).resolve()
    dest_zip = Path(dest_zip)
    count = 0
    with zipfile.ZipFile(dest_zip, "w", zipfile.ZIP_DEFLATED) as zf:
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = sorted(d for d in dirnames if d not in EXPORT_SKIP)
            for fname in sorted(filenames):
                path = Path(dirpath) / fname
                if path.resolve() == dest_zip.resolve():
                    continue
                zf.write(path, Path(root.name) / path.relative_to(root))
                count += 1
    return dest_zip, count


BUILD_DIRS = ("dist", "build", "out", "release", "bin/Release", "target/release", "publish")


def build_output(project_root: Path) -> Path | None:
    """Pasta com o aplicativo construído (a mais recente), se houver."""
    root = Path(project_root)
    found = [root / d for d in BUILD_DIRS if (root / d).is_dir() and any((root / d).iterdir())]
    return max(found, key=lambda p: p.stat().st_mtime) if found else None


def zip_folder(folder: Path, dest_zip: Path, arc_root: str) -> tuple[Path, int]:
    """Compacta uma pasta inteira (ex.: dist/ com o app pronto)."""
    folder = Path(folder).resolve()
    dest_zip = Path(dest_zip)
    count = 0
    with zipfile.ZipFile(dest_zip, "w", zipfile.ZIP_DEFLATED) as zf:
        for dirpath, dirnames, filenames in os.walk(folder):
            dirnames[:] = sorted(d for d in dirnames if d != "__pycache__")
            for fname in sorted(filenames):
                path = Path(dirpath) / fname
                if path.resolve() == dest_zip.resolve():
                    continue
                zf.write(path, Path(arc_root) / path.relative_to(folder))
                count += 1
    return dest_zip, count


@dataclass
class ProjectInfo:
    root: Path
    name: str
    stack: str
    manifests: list[str] = field(default_factory=list)
    file_count: int = 0
    has_tests: bool = False
    has_readme: bool = False
    has_git: bool = False


def inspect_project(root: Path) -> ProjectInfo:
    root = Path(root).resolve()
    manifests = sorted(n for n in MANIFESTS if (root / n).exists())
    manifests += sorted(p.name for p in root.glob("*.sln")) + sorted(p.name for p in root.glob("*.csproj"))
    ext_count: dict[str, int] = {}
    files = 0
    has_tests = False
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in EXPORT_SKIP]
        if Path(dirpath).name in ("tests", "test", "__tests__", "spec"):
            has_tests = True
        for f in filenames:
            files += 1
            low = f.lower()
            if low.startswith("test_") or low.endswith(("_test.py", ".test.js", ".test.ts", ".spec.ts", "tests.cs")):
                has_tests = True
            ext = Path(f).suffix.lower()
            if ext in EXT_STACK:
                ext_count[EXT_STACK[ext]] = ext_count.get(EXT_STACK[ext], 0) + 1
        if files > 50_000:
            break

    stacks = [MANIFESTS[m] for m in manifests if m in MANIFESTS]
    if any(m.endswith((".sln", ".csproj")) for m in manifests):
        stacks.append(".NET / C#")
    if (root / "package.json").exists():
        try:
            text = (root / "package.json").read_text(encoding="utf-8", errors="ignore")
            for fw, label in (('"react"', "React"), ('"vue"', "Vue"), ('"next"', "Next.js"),
                              ('"electron"', "Electron"), ('"@angular/core"', "Angular")):
                if fw in text:
                    stacks.append(label)
        except OSError:
            pass
    if "Python" in stacks or ext_count.get("Python"):
        for req in ("requirements.txt", "pyproject.toml"):
            p = root / req
            if p.exists() and "pyside6" in p.read_text(encoding="utf-8", errors="ignore").lower():
                stacks.append("PySide6")
    if not stacks and ext_count:
        stacks = [max(ext_count, key=ext_count.get)]
    stack = " / ".join(dict.fromkeys(stacks)) or "Desconhecido"
    return ProjectInfo(
        root=root, name=root.name, stack=stack, manifests=manifests, file_count=files,
        has_tests=has_tests,
        has_readme=any((root / n).exists() for n in ("README.md", "README.txt", "README", "readme.md")),
        has_git=(root / ".git").exists(),
    )
