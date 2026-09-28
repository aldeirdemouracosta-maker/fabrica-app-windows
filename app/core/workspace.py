
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import hashlib
import json
import os
import shutil
import time
import zipfile


@dataclass
class ProjectInfo:
    root: Path
    name: str
    stack: str
    manifests: list[str]
    file_count: int


class WorkspaceError(RuntimeError):
    pass


class WorkspaceManager:
    SKIP_DIRS = {
        ".git", ".venv", "venv", "node_modules", "__pycache__",
        ".idea", ".vscode", "dist", "build", ".fabrica"
    }

    def __init__(self, workspace_root: Path):
        self.workspace_root = Path(workspace_root).resolve()
        self.projects_root = self.workspace_root / "projetos"
        self.projects_root.mkdir(parents=True, exist_ok=True)

    def open_project(self, path: str | Path) -> ProjectInfo:
        root = Path(path).expanduser().resolve()
        if not root.is_dir():
            raise WorkspaceError(f"Diretório inválido: {root}")
        info = self.inspect_project(root)
        self.create_checkpoint(root, reason="open")
        return info

    def import_zip(self, zip_path: str | Path) -> ProjectInfo:
        zip_path = Path(zip_path).expanduser().resolve()
        if not zip_path.is_file():
            raise WorkspaceError(f"ZIP não encontrado: {zip_path}")
        if zip_path.suffix.lower() != ".zip":
            raise WorkspaceError("O arquivo selecionado não é ZIP.")

        dest = self._unique_destination(
            self.projects_root / self._safe_project_name(zip_path.stem)
        )
        dest.mkdir(parents=True, exist_ok=False)

        try:
            self._safe_extract(zip_path, dest)
            root = self._collapse_single_root(dest)
            info = self.inspect_project(root)
            self.create_checkpoint(root, reason="import")
            return info
        except Exception:
            shutil.rmtree(dest, ignore_errors=True)
            raise

    def inspect_project(self, root: Path) -> ProjectInfo:
        root = Path(root).resolve()
        manifests = self._find_manifests(root)
        stack = self._detect_stack(root, manifests)
        file_count = sum(1 for _ in self.iter_files(root))
        return ProjectInfo(root, root.name, stack, manifests, file_count)

    def iter_files(self, root: Path, max_files: int = 5000):
        count = 0
        for base, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if d not in self.SKIP_DIRS]
            for name in files:
                yield Path(base) / name
                count += 1
                if count >= max_files:
                    return

    def create_checkpoint(self, root: Path, reason: str = "manual") -> Path:
        root = Path(root).resolve()
        out_dir = root / ".fabrica" / "checkpoints"
        out_dir.mkdir(parents=True, exist_ok=True)

        stamp = time.strftime("%Y%m%d-%H%M%S")
        meta = {
            "timestamp": stamp,
            "reason": reason,
            "project": root.name,
            "files": [],
        }

        for p in self.iter_files(root):
            try:
                rel = p.relative_to(root).as_posix()
                if rel.startswith(".fabrica/"):
                    continue
                stat = p.stat()
                meta["files"].append({
                    "path": rel,
                    "size": stat.st_size,
                    "sha256": self._sha256(p) if stat.st_size <= 50 * 1024 * 1024 else None,
                })
            except OSError:
                continue

        out = out_dir / f"{stamp}-{reason}.json"
        out.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        return out

    def tree_entries(self, root: Path, max_depth: int = 4, max_entries: int = 1000):
        root = Path(root).resolve()
        entries = []
        seen = 0

        def walk(folder: Path, depth: int):
            nonlocal seen
            if depth > max_depth or seen >= max_entries:
                return
            try:
                children = sorted(
                    [p for p in folder.iterdir() if p.name not in self.SKIP_DIRS],
                    key=lambda p: (not p.is_dir(), p.name.lower())
                )
            except OSError:
                return

            for p in children:
                if seen >= max_entries:
                    return
                seen += 1
                entries.append((p, depth))
                if p.is_dir():
                    walk(p, depth + 1)

        walk(root, 0)
        return entries

    def _find_manifests(self, root: Path) -> list[str]:
        candidates = [
            "pyproject.toml", "requirements.txt", "setup.py", "Pipfile",
            "package.json", "pnpm-lock.yaml", "yarn.lock",
            "Cargo.toml", "CMakeLists.txt", "meson.build",
            "pom.xml", "build.gradle", "build.gradle.kts",
            "go.mod", "composer.json",
        ]
        found = [name for name in candidates if (root / name).exists()]
        found.extend(p.name for p in root.glob("*.csproj"))
        return found

    def _detect_stack(self, root: Path, manifests: list[str]) -> str:
        m = set(manifests)
        if {"pyproject.toml", "requirements.txt", "setup.py", "Pipfile"} & m:
            ui = " / PySide6" if self._contains_text(root, ("PySide6", "PyQt6", "PyQt5")) else ""
            return "Python" + ui
        if "package.json" in m:
            return "Node / JavaScript"
        if "Cargo.toml" in m:
            return "Rust"
        if {"CMakeLists.txt", "meson.build"} & m:
            return "C / C++"
        if {"pom.xml", "build.gradle", "build.gradle.kts"} & m:
            return "Java / JVM"
        if "go.mod" in m:
            return "Go"
        if any(x.endswith(".csproj") for x in manifests):
            return ".NET / C#"

        ext_counts = {}
        for p in self.iter_files(root, max_files=1000):
            ext_counts[p.suffix.lower()] = ext_counts.get(p.suffix.lower(), 0) + 1

        mapping = {
            ".py": "Python", ".js": "JavaScript", ".ts": "TypeScript",
            ".rs": "Rust", ".cpp": "C++", ".c": "C", ".java": "Java",
            ".cs": "C#", ".go": "Go",
        }
        if ext_counts:
            ext = max(ext_counts.items(), key=lambda kv: kv[1])[0]
            if ext in mapping:
                return mapping[ext]
        return "Desconhecido"

    def _contains_text(self, root: Path, needles: tuple[str, ...]) -> bool:
        for name in ("requirements.txt", "pyproject.toml", "setup.py"):
            p = root / name
            if p.exists():
                try:
                    text = p.read_text(encoding="utf-8", errors="ignore")
                    if any(n.lower() in text.lower() for n in needles):
                        return True
                except OSError:
                    pass
        return False

    def _safe_extract(self, zip_path: Path, dest: Path):
        dest_resolved = dest.resolve()
        max_files = 20000
        max_total = 2 * 1024 * 1024 * 1024
        total = 0

        with zipfile.ZipFile(zip_path, "r") as zf:
            infos = zf.infolist()
            if len(infos) > max_files:
                raise WorkspaceError("ZIP recusado: arquivos demais.")

            for info in infos:
                total += info.file_size
                if total > max_total:
                    raise WorkspaceError("ZIP recusado: conteúdo extraído excede 2 GiB.")

                member = Path(info.filename)
                if member.is_absolute() or ".." in member.parts:
                    raise WorkspaceError("ZIP recusado: tentativa de Zip Slip detectada.")

                target = (dest / member).resolve()
                if target != dest_resolved and dest_resolved not in target.parents:
                    raise WorkspaceError("ZIP recusado: caminho fora do workspace.")

            zf.extractall(dest)

    def _collapse_single_root(self, dest: Path) -> Path:
        children = [p for p in dest.iterdir() if p.name != "__MACOSX"]
        if len(children) == 1 and children[0].is_dir():
            return children[0]
        return dest

    @staticmethod
    def _safe_project_name(name: str) -> str:
        cleaned = "".join(
            c if c.isalnum() or c in "-_." else "_" for c in name
        ).strip("._")
        return cleaned or "projeto"

    @staticmethod
    def _unique_destination(base: Path) -> Path:
        if not base.exists():
            return base
        for i in range(2, 1000):
            candidate = base.with_name(f"{base.name}-{i}")
            if not candidate.exists():
                return candidate
        raise WorkspaceError("Não foi possível criar um diretório único.")

    @staticmethod
    def _sha256(path: Path) -> str:
        h = hashlib.sha256()
        with path.open("rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                h.update(chunk)
        return h.hexdigest()
