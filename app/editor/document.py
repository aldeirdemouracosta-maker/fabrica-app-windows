
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


TEXT_EXTENSIONS = {
    ".py", ".pyw", ".js", ".jsx", ".ts", ".tsx", ".json", ".md", ".txt",
    ".toml", ".yaml", ".yml", ".ini", ".cfg", ".css", ".html", ".htm",
    ".xml", ".java", ".kt", ".rs", ".c", ".h", ".cpp", ".hpp", ".cs",
    ".go", ".sh", ".ps1", ".bat", ".cmd", ".sql", ".svg"
}

MAX_EDITOR_FILE_SIZE = 2 * 1024 * 1024  # 2 MiB


class EditorError(RuntimeError):
    pass


@dataclass
class DocumentState:
    path: Path
    original_text: str
    current_text: str
    encoding: str = "utf-8"
    newline: str = "\n"

    @property
    def dirty(self) -> bool:
        return self.current_text != self.original_text

    @property
    def name(self) -> str:
        return self.path.name


def is_text_editable(path: Path) -> bool:
    path = Path(path)
    if path.suffix.lower() in TEXT_EXTENSIONS:
        return True
    return path.name.lower() in {
        "dockerfile", "makefile", "license", "readme", ".gitignore", ".editorconfig"
    }


def load_document(path: Path) -> DocumentState:
    path = Path(path).resolve()
    if not path.is_file():
        raise EditorError(f"Arquivo inválido: {path}")
    if path.stat().st_size > MAX_EDITOR_FILE_SIZE:
        raise EditorError("Arquivo muito grande para o editor interno (> 2 MiB).")
    if not is_text_editable(path):
        raise EditorError("Este tipo de arquivo não está habilitado no editor de texto.")

    data = path.read_bytes()
    if b"\x00" in data[:4096]:
        raise EditorError("Arquivo binário detectado.")

    text = data.decode("utf-8", errors="replace")
    newline = "\r\n" if "\r\n" in text else ("\r" if "\r" in text else "\n")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return DocumentState(path=path, original_text=text, current_text=text, newline=newline)


def save_document(state: DocumentState, text: str) -> None:
    state.path.write_text(text, encoding=state.encoding, newline=state.newline)
    state.current_text = text
    state.original_text = text
