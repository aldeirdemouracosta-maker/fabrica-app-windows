from pathlib import Path
import hashlib
import json
import zipfile
import time

ROOT = Path(__file__).resolve().parents[3]
OUT_DIR = ROOT / "packaging" / "windows" / "release"
OUT_DIR.mkdir(exist_ok=True)
OUT = OUT_DIR / "Fabrica-App-2.0.0-source.zip"

SKIP = {
    ".git", ".pytest_cache", "__pycache__", ".venv", "venv",
    "dist", "build", "node_modules"
}

with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
    for p in ROOT.rglob("*"):
        if not p.is_file():
            continue
        rel = p.relative_to(ROOT)
        if any(part in SKIP for part in rel.parts):
            continue
        if rel == Path("packaging/windows/release/Fabrica-App-2.0.0-source.zip"):
            continue
        z.write(p, rel)

h = hashlib.sha256()
with OUT.open("rb") as f:
    for chunk in iter(lambda: f.read(1024 * 1024), b""):
        h.update(chunk)

meta = {
    "artifact": OUT.name,
    "sha256": h.hexdigest(),
    "size": OUT.stat().st_size,
    "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
}
(OUT_DIR / "Fabrica-App-2.0.0-source.sha256.json").write_text(
    json.dumps(meta, ensure_ascii=False, indent=2),
    encoding="utf-8",
)
print(json.dumps(meta, ensure_ascii=False, indent=2))
