
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import hashlib
import json
import shutil
import time
import zipfile


@dataclass
class ReleaseArtifact:
    path: str
    sha256: str
    size: int


class ReleaseBuilder:
    """Empacotador seguro inicial: ZIP portátil + manifesto + SHA-256."""

    def __init__(self, project_root: Path):
        self.root = Path(project_root).resolve()

    def build_portable_zip(self, output_dir: Path) -> ReleaseArtifact:
        output_dir = Path(output_dir).resolve()
        output_dir.mkdir(parents=True, exist_ok=True)

        stamp = time.strftime("%Y%m%d-%H%M%S")
        out = output_dir / f"{self.root.name}-{stamp}.zip"

        skip = {".git", ".fabrica", ".venv", "venv", "__pycache__", ".pytest_cache"}
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for p in self.root.rglob("*"):
                if not p.is_file():
                    continue
                rel = p.relative_to(self.root)
                if any(part in skip for part in rel.parts):
                    continue
                z.write(p, rel)

        digest = self._sha256(out)
        manifest = {
            "project": self.root.name,
            "artifact": out.name,
            "sha256": digest,
            "size": out.stat().st_size,
        }
        (output_dir / f"{out.stem}.manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2),
            encoding="utf-8"
        )
        return ReleaseArtifact(str(out), digest, out.stat().st_size)

    @staticmethod
    def _sha256(path: Path) -> str:
        h = hashlib.sha256()
        with path.open("rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                h.update(chunk)
        return h.hexdigest()
