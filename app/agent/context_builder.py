
from __future__ import annotations
from pathlib import Path

TEXT_EXTS = {
    ".py", ".pyw", ".js", ".ts", ".tsx", ".jsx", ".json", ".md", ".txt",
    ".toml", ".yaml", ".yml", ".ini", ".cfg", ".css", ".html", ".htm",
    ".xml", ".java", ".kt", ".rs", ".c", ".h", ".cpp", ".hpp", ".cs",
    ".go", ".sh", ".ps1", ".bat", ".cmd"
}
IMPORTANT_NAMES = {
    "README.md", "requirements.txt", "pyproject.toml", "package.json",
    "Cargo.toml", "CMakeLists.txt", "pom.xml", "build.gradle", "go.mod"
}

class ContextBuilder:
    def __init__(self, max_total_chars: int = 60000, max_file_chars: int = 12000):
        self.max_total_chars = max_total_chars
        self.max_file_chars = max_file_chars
        self.last_included = 0
        self.last_skipped = 0
        self.last_cut_files = 0

    def build(self, root: Path, request: str = "", max_total_chars: int | None = None) -> str:
        """Monta o contexto. ``last_*`` informa o que ficou de fora."""
        root = Path(root).resolve()
        limit = max_total_chars or self.max_total_chars
        candidates = self._rank_files(root, request)
        chunks = []
        total = 0
        cut_files = 0

        for p in candidates:
            try:
                text = p.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            if not text.strip():
                continue

            file_cap = min(self.max_file_chars, limit)
            if len(text) > file_cap:
                text = text[:file_cap]
                cut_files += 1
            rel = p.relative_to(root).as_posix()
            chunk = f"\n===== FILE: {rel} =====\n{text}\n"
            if total + len(chunk) > limit:
                break
            chunks.append(chunk)
            total += len(chunk)

        self.last_included = len(chunks)
        self.last_skipped = len(candidates) - len(chunks)
        self.last_cut_files = cut_files
        return "".join(chunks)

    def _rank_files(self, root: Path, request: str):
        words = {w.lower() for w in request.split() if len(w) >= 4}
        files = []
        for p in root.rglob("*"):
            if not p.is_file():
                continue
            if any(part in {".git", ".venv", "venv", "node_modules", "__pycache__", ".fabrica", "dist", "build"} for part in p.parts):
                continue
            if p.suffix.lower() not in TEXT_EXTS and p.name not in IMPORTANT_NAMES:
                continue

            score = 0
            if p.name in IMPORTANT_NAMES:
                score += 50
            name_l = p.name.lower()
            rel_l = p.relative_to(root).as_posix().lower()
            score += sum(10 for w in words if w in name_l or w in rel_l)
            if p.suffix.lower() in {".py", ".js", ".ts", ".tsx", ".rs", ".cpp", ".java", ".cs"}:
                score += 5
            files.append((score, p))

        files.sort(key=lambda item: (-item[0], item[1].as_posix().lower()))
        return [p for _, p in files[:80]]
