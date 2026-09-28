"""
Histórico de alterações feitas pelo agente, com Rollback.

Cada execução do agente é uma "transação": antes de tocar um arquivo pela
primeira vez, uma cópia é guardada em <projeto>/.fabrica/historico/<id>/.
O Rollback restaura as cópias e apaga os arquivos que o agente criou.
"""

from __future__ import annotations

import difflib
import json
import shutil
import time
from dataclasses import dataclass
from pathlib import Path

META_DIR = ".fabrica"


class HistoryError(RuntimeError):
    pass


def resolve_inside(root: Path, rel: str) -> Path:
    """Resolve um caminho vindo da IA e recusa qualquer coisa fora do projeto ou em .fabrica."""
    root = Path(root).resolve()
    rel = str(rel).replace("\\", "/").strip()
    if not rel:
        raise HistoryError("Caminho vazio.")
    target = (root / rel).resolve()
    if target != root and root not in target.parents:
        raise HistoryError(f"Caminho fora do projeto não é permitido: {rel}")
    if target != root and META_DIR in target.relative_to(root).parts:
        raise HistoryError("A pasta .fabrica é reservada ao aplicativo.")
    return target


@dataclass
class HistoryEntry:
    id: str
    summary: str
    files: list[dict]
    rolled_back: bool


class ChangeSet:
    """Uma execução do agente. Faz backup de cada arquivo na primeira alteração."""

    def __init__(self, project_root: Path, summary: str):
        self.root = Path(project_root).resolve()
        base = self.root / META_DIR / "historico"
        stamp = time.strftime("%Y%m%d-%H%M%S")
        cid, n = stamp, 1
        while (base / cid).exists():
            n += 1
            cid = f"{stamp}-{n}"
        self.id = cid
        self.dir = base / cid
        self.summary = summary
        self.files: list[dict] = []
        self._seen: set[str] = set()

    @property
    def changed_files(self) -> list[str]:
        return [f["path"] for f in self.files]

    def _backup(self, target: Path):
        rel = target.relative_to(self.root).as_posix()
        if rel in self._seen:
            return
        existed = target.exists()
        if existed:
            dest = self.dir / "backup" / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, dest)
        self.files.append({"path": rel, "existed": existed})
        self._seen.add(rel)
        self._save()

    def write(self, rel: str, content: str) -> Path:
        target = resolve_inside(self.root, rel)
        if target.is_dir():
            raise HistoryError(f"{rel} é uma pasta.")
        self._backup(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        with open(target, "w", encoding="utf-8", newline="") as fh:
            fh.write(content)
        return target

    def _save(self):
        self.dir.mkdir(parents=True, exist_ok=True)
        meta = {"id": self.id, "summary": self.summary, "files": self.files}
        (self.dir / "manifest.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")


class History:
    def __init__(self, project_root: Path):
        self.root = Path(project_root).resolve()
        self.base = self.root / META_DIR / "historico"

    def entries(self) -> list[HistoryEntry]:
        out = []
        if not self.base.exists():
            return out
        for d in sorted(self.base.iterdir(), reverse=True):
            manifest = d / "manifest.json"
            if not manifest.exists():
                continue
            try:
                meta = json.loads(manifest.read_text(encoding="utf-8"))
            except ValueError:
                continue
            out.append(HistoryEntry(
                id=meta["id"],
                summary=meta.get("summary", ""),
                files=meta.get("files", []),
                rolled_back=(d / "desfeito.txt").exists(),
            ))
        return out

    def rollback(self, change_id: str) -> list[str]:
        d = self.base / change_id
        manifest = d / "manifest.json"
        if not manifest.exists():
            raise HistoryError(f"Alteração não encontrada: {change_id}")
        if (d / "desfeito.txt").exists():
            raise HistoryError("Esta alteração já foi desfeita.")
        meta = json.loads(manifest.read_text(encoding="utf-8"))
        restored = []
        for item in meta.get("files", []):
            target = resolve_inside(self.root, item["path"])
            if item.get("existed"):
                backup = d / "backup" / item["path"]
                if not backup.exists():
                    raise HistoryError(f"Backup ausente: {item['path']}")
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(backup, target)
            elif target.exists():
                target.unlink()
            restored.append(item["path"])
        (d / "desfeito.txt").write_text(time.strftime("%Y-%m-%d %H:%M:%S"), encoding="utf-8")
        return restored

    def diff(self, change_id: str) -> str:
        """Diferença (formato unificado) entre o backup e o estado atual de cada arquivo."""
        d = self.base / change_id
        try:
            meta = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            raise HistoryError(f"Alteração não encontrada: {change_id}") from e
        parts = []
        for item in meta.get("files", []):
            rel = item["path"]
            before = ""
            if item.get("existed"):
                backup = d / "backup" / rel
                before = backup.read_text(encoding="utf-8", errors="replace") if backup.exists() else ""
            current = self.root / rel
            after = current.read_text(encoding="utf-8", errors="replace") if current.exists() else ""
            parts.append("".join(difflib.unified_diff(
                before.splitlines(True), after.splitlines(True),
                fromfile=f"a/{rel}" if item.get("existed") else "/dev/null",
                tofile=f"b/{rel}" if current.exists() else "/dev/null",
            )))
        return "\n".join(p for p in parts if p) or "Sem diferenças (arquivos iguais ao original)."
