"""Checkpoints restauráveis do projeto.

Cada checkpoint é uma pasta ``.fabrica/checkpoints/<id>/`` com:
- ``manifest.json``: data, motivo, lista de arquivos (caminho, tamanho, sha256);
- ``files/``: cópia dos arquivos. Arquivos iguais ao checkpoint anterior viram
  hard links (não ocupam espaço extra quando o sistema permite).

Ignora pastas pesadas/geradas (.git, venvs, node_modules, builds). Mantém os
últimos ``MAX_CHECKPOINTS``. Checkpoints antigos (só ``<id>.json``, sem cópia)
continuam listados, mas não podem ser restaurados.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import hashlib
import json
import os
import re
import shutil
import time

SKIP_DIRS = {
    ".git", ".hg", ".svn", ".venv", "venv", "env", "node_modules", "__pycache__",
    ".pytest_cache", ".mypy_cache", ".tox", ".idea", ".vscode", "dist", "build",
    "target", ".fabrica",
}
MAX_CHECKPOINTS = 20
MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_TOTAL_BYTES = 300 * 1024 * 1024
MAX_FILES = 20000


class CheckpointError(RuntimeError):
    pass


def unique_id(parent: Path, suffix: str = "") -> str:
    """Identificador ordenável por data e único dentro de ``parent``."""
    instant = time.time_ns()
    base = time.strftime("%Y%m%d-%H%M%S", time.localtime(instant // 10**9)) + f"-{instant % 10**9:09d}"
    suffix = re.sub(r"[^A-Za-z0-9_-]+", "-", suffix).strip("-")[:40]
    # Desempate antes do motivo para preservar ordem mesmo com relógio fixo.
    n = 0
    if parent.exists():
        for item in parent.glob(base + "-*"):
            part = item.stem[len(base)+1:].split("-", 1)[0]
            if len(part) == 8 and part.isdigit():
                n = max(n, int(part) + 1)
    return f"{base}-{n:08d}" + (f"-{suffix}" if suffix else "")


def _same_bytes(current: Path, snapshot: Path) -> bool:
    try:
        with current.open("rb") as a, snapshot.open("rb") as b:
            while True:
                block = a.read(65536)
                if block != b.read(65536):
                    return False
                if not block:
                    return True
    except OSError:
        return False


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


@dataclass
class CheckpointInfo:
    path: Path
    timestamp: str
    reason: str
    project: str
    file_count: int
    restorable: bool = False
    complete: bool = True

    @property
    def id(self) -> str:
        return self.path.stem if self.path.suffix == ".json" else self.path.name


class CheckpointStore:
    def __init__(self, project_root: Path, max_checkpoints: int = MAX_CHECKPOINTS):
        self.root = Path(project_root).resolve()
        self.dir = self.root / ".fabrica" / "checkpoints"
        self.max_checkpoints = max_checkpoints

    # ----- leitura -----

    def list(self) -> list[CheckpointInfo]:
        if not self.dir.exists():
            return []
        out = []
        for p in self.dir.iterdir():
            manifest = p / "manifest.json" if p.is_dir() else p
            if manifest.suffix != ".json" or not manifest.is_file():
                continue
            try:
                data = json.loads(manifest.read_text(encoding="utf-8"))
            except Exception:
                continue
            out.append(CheckpointInfo(
                path=p,
                timestamp=str(data.get("timestamp", "")),
                reason=str(data.get("reason", "")),
                project=str(data.get("project", "")),
                file_count=len(data.get("files", [])),
                restorable=p.is_dir(),
                complete=bool(data.get("complete", True)),
            ))
        out.sort(key=lambda c: c.id, reverse=True)
        return out

    def load_raw(self, checkpoint: CheckpointInfo) -> dict:
        manifest = checkpoint.path / "manifest.json" if checkpoint.path.is_dir() else checkpoint.path
        return json.loads(manifest.read_text(encoding="utf-8"))

    def get(self, checkpoint_id: str) -> CheckpointInfo:
        for cp in self.list():
            if cp.id == checkpoint_id:
                return cp
        raise CheckpointError(f"Checkpoint não encontrado: {checkpoint_id}")

    # ----- criação -----

    def project_files(self):
        for base, dirs, files in os.walk(self.root):
            dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
            for name in sorted(files):
                p = Path(base) / name
                if p.is_file() and not p.is_symlink():
                    yield p

    def create(self, reason: str = "manual", prune: bool = True) -> Path:
        """Cria um checkpoint; se nada mudou desde o último, devolve o último."""
        previous = self._latest_restorable()
        prev_data = self.load_raw(previous) if previous is not None else {}
        prev_files = {f["path"]: f for f in prev_data.get("files", [])}
        prev_hashes = {rel: f.get("sha256") for rel, f in prev_files.items()}

        entries, skipped, complete = [], [], True
        total = 0
        for p in self.project_files():
            rel = p.relative_to(self.root).as_posix()
            st = p.stat()
            if st.st_size > MAX_FILE_BYTES:
                skipped.append(rel)
                continue
            if len(entries) >= MAX_FILES or total + st.st_size > MAX_TOTAL_BYTES:
                complete = False
                break
            old = prev_files.get(rel)
            if (old and old.get("size") == st.st_size and old.get("mtime_ns") == st.st_mtime_ns
                    and _same_bytes(p, previous.path / "files" / rel)):
                digest = old.get("sha256")
            else:
                digest = _sha256(p)
            entries.append({"path": rel, "size": st.st_size, "mtime_ns": st.st_mtime_ns, "sha256": digest})
            total += st.st_size

        if previous is not None:
            same = (
                prev_data.get("complete", True) == complete
                and prev_data.get("skipped", []) == skipped
                and prev_hashes == {e["path"]: e["sha256"] for e in entries}
            )
            if same:
                return previous.path

        self.dir.mkdir(parents=True, exist_ok=True)
        cp_dir = self.dir / unique_id(self.dir, reason)
        files_dir = cp_dir / "files"
        files_dir.mkdir(parents=True)
        for e in entries:
            dst = files_dir / e["path"]
            dst.parent.mkdir(parents=True, exist_ok=True)
            src = self.root / e["path"]
            if previous is not None and prev_hashes.get(e["path"]) == e["sha256"]:
                try:
                    os.link(previous.path / "files" / e["path"], dst)
                    continue
                except OSError:
                    pass
            shutil.copy2(src, dst)

        manifest = {
            "timestamp": time.strftime("%Y%m%d-%H%M%S"),
            "reason": reason,
            "project": self.root.name,
            "complete": complete,
            "skipped": skipped,
            "files": entries,
        }
        (cp_dir / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        if prune:
            self.prune()
        return cp_dir

    def prune(self):
        restorable = [c for c in self.list() if c.restorable]
        for old in restorable[self.max_checkpoints:]:
            shutil.rmtree(old.path, ignore_errors=True)

    def _latest_restorable(self) -> CheckpointInfo | None:
        for cp in self.list():
            if cp.restorable:
                return cp
        return None

    # ----- restauração -----

    def _target(self, rel: str) -> Path:
        p = (self.root / rel).resolve()
        if p == self.root or self.root not in p.parents or ".fabrica" in p.relative_to(self.root).parts:
            raise CheckpointError(f"Caminho inválido no checkpoint: {rel}")
        return p

    def restore(self, checkpoint_id: str) -> Path:
        """Volta o projeto ao estado do checkpoint.

        Antes cria um checkpoint "antes-de-restaurar" (a restauração também
        pode ser desfeita). Arquivos criados depois do checkpoint são removidos
        somente se o checkpoint estiver completo. Devolve o checkpoint de segurança.
        """
        cp = self.get(checkpoint_id)
        if not cp.restorable:
            raise CheckpointError("Este checkpoint é do formato antigo (só lista de arquivos) e não pode ser restaurado.")
        data = self.load_raw(cp)
        files = data.get("files", [])
        # Valida tudo antes de alterar qualquer coisa.
        targets = [(f["path"], self._target(f["path"])) for f in files]
        for rel, _ in targets:
            if not (cp.path / "files" / rel).is_file():
                raise CheckpointError(f"Cópia ausente no checkpoint: {rel}")

        safety = self.create("antes-de-restaurar", prune=False)

        for rel, target in targets:
            # Um pai que hoje é arquivo (antes era pasta) precisa sair do caminho.
            for parent in reversed(target.relative_to(self.root).parents[:-1]):
                anc = self.root / parent
                if anc.is_file() or anc.is_symlink():
                    anc.unlink()
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.is_dir() and not target.is_symlink():
                shutil.rmtree(target)  # hoje é pasta, no checkpoint era arquivo
            elif target.exists() or target.is_symlink():
                target.unlink()  # não altera o arquivo compartilhado por hard link
            shutil.copy2(cp.path / "files" / rel, target)

        if data.get("complete", True):
            keep = {f["path"] for f in files} | set(data.get("skipped", []))
            for p in list(self.project_files()):
                rel = p.relative_to(self.root).as_posix()
                if rel not in keep:
                    p.unlink()

        self.prune()
        return safety


# Compatibilidade com o nome antigo.
CheckpointHistory = CheckpointStore
