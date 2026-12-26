
from __future__ import annotations
from pathlib import Path
import difflib
import hashlib
from app.agent.rattle_policy import policy
import json
import shutil

from app.history.checkpoints import unique_id

class TransactionError(RuntimeError):
    pass

class ChangeTransaction:
    def __init__(self, project_root: Path):
        self.root = Path(project_root).resolve()
        self.meta_root = self.root / ".fabrica"
        self.tx_root = self.meta_root / "transactions"
        self.tx_root.mkdir(parents=True, exist_ok=True)

    def validate_relative_path(self, rel: str) -> Path:
        rel = rel.replace("\\", "/").lstrip("/")
        p = (self.root / rel).resolve()
        if p == self.root or self.root not in p.parents:
            raise TransactionError(f"Caminho recusado: {rel}")
        if ".fabrica" in p.relative_to(self.root).parts:
            raise TransactionError("A IA não pode alterar arquivos internos de .fabrica.")
        return p

    def diff_for(self, rel: str, new_content: str) -> str:
        p = self.validate_relative_path(rel)
        try:
            old = p.read_text(encoding="utf-8", errors="ignore") if p.exists() else ""
        except OSError as e:
            raise TransactionError(str(e)) from e

        diff = difflib.unified_diff(
            old.splitlines(True),
            new_content.splitlines(True),
            fromfile=f"a/{rel}",
            tofile=f"b/{rel}",
        )
        return "".join(diff)

    def preview(self, changes) -> str:
        parts = []
        for change in changes:
            parts.append(self.diff_for(change.path, change.content))
        return "\n".join(p for p in parts if p.strip())

    def apply(self, changes, summary: str = "") -> str:
        tx_id = unique_id(self.tx_root)
        tx_dir = self.tx_root / tx_id
        backup_dir = tx_dir / "backup"
        backup_dir.mkdir(parents=True, exist_ok=True)

        manifest = {
            "id": tx_id,
            "summary": summary,
            "files": [],
        }

        # Validate all paths before writing anything.
        targets = []
        for ch in changes:
            target = self.validate_relative_path(ch.path)
            targets.append((ch, target))

        for ch, target in targets:
            rel = target.relative_to(self.root)
            backup = backup_dir / rel
            existed = target.exists()

            if existed:
                backup.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(target, backup)

            manifest["files"].append({
                "path": rel.as_posix(),
                "existed": existed,
                "applied_sha256": hashlib.sha256(ch.content.encode("utf-8")).hexdigest(),
            })

        (tx_dir / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2),
            encoding="utf-8"
        )

        try:
            for ch, target in targets:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(ch.content.encode("utf-8"))
        except Exception:
            self._restore(tx_dir, manifest)
            raise

        return tx_id

    def rollback(self, tx_id: str):
        tx_dir = self.tx_root / tx_id
        manifest_path = tx_dir / "manifest.json"
        if not manifest_path.exists():
            raise TransactionError(f"Transação não encontrada: {tx_id}")

        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        backup_dir = tx_dir / "backup"

        # Conferir todos os alvos antes de restaurar o primeiro.
        for item in manifest.get("files", []):
            rel = item["path"]
            target = self.validate_relative_path(rel)
            if item["existed"] and not (backup_dir / rel).is_file():
                raise TransactionError(f"Backup ausente: {rel}")
            expected = item.get("applied_sha256")
            if expected:
                changed = (target != self.root / rel or not target.is_file()
                           or hashlib.sha256(target.read_bytes()).hexdigest() != expected)
                if policy(16, True, False, changed) == 51:
                    raise TransactionError(f"{rel} mudou após a aplicação. Rollback cancelado.")
        self._restore(tx_dir, manifest)

    def _restore(self, tx_dir, manifest):
        backup_dir = tx_dir / "backup"
        for item in manifest.get("files", []):
            target = self.validate_relative_path(item["path"])
            backup = backup_dir / item["path"]

            if item.get("existed"):
                if not backup.exists():
                    raise TransactionError(f"Backup ausente: {item['path']}")
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(backup, target)
            else:
                if target.exists():
                    target.unlink()

        (tx_dir / "rolled_back.txt").write_text("rollback concluído\n", encoding="utf-8")
