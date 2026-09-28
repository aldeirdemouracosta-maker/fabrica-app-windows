"""Editor de código simples: abas, realce de sintaxe leve, salvar com Ctrl+S."""

from __future__ import annotations

import re
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont, QKeySequence, QShortcut, QSyntaxHighlighter, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import QMessageBox, QPlainTextEdit, QTabWidget

MAX_BYTES = 2 * 1024 * 1024

KEYWORDS = {
    "and", "as", "async", "await", "break", "case", "catch", "class", "const", "continue", "def",
    "default", "del", "elif", "else", "enum", "except", "export", "extends", "false", "False", "finally",
    "for", "from", "func", "function", "if", "import", "in", "interface", "is", "let", "match", "namespace",
    "new", "None", "not", "null", "or", "package", "pass", "private", "protected", "public", "raise",
    "return", "static", "struct", "switch", "this", "throw", "true", "True", "try", "type", "using",
    "var", "void", "while", "with", "yield",
}


def _fmt(color: str, bold: bool = False, italic: bool = False) -> QTextCharFormat:
    f = QTextCharFormat()
    f.setForeground(QColor(color))
    if bold:
        f.setFontWeight(QFont.Bold)
    f.setFontItalic(italic)
    return f


class Highlighter(QSyntaxHighlighter):
    RULES = [
        (re.compile(r"\b(" + "|".join(sorted(KEYWORDS)) + r")\b"), _fmt("#4fc3ff", bold=True)),
        (re.compile(r"\b\d+(\.\d+)?\b"), _fmt("#f5b86b")),
        (re.compile(r"\b[A-Za-z_]\w*(?=\()"), _fmt("#7ee0b8")),
        (re.compile(r"(\"[^\"\n]*\"|'[^'\n]*'|`[^`\n]*`)"), _fmt("#e6c07b")),
        (re.compile(r"(#|//).*$"), _fmt("#5f7f92", italic=True)),
    ]

    def highlightBlock(self, text):
        for rx, fmt in self.RULES:
            for m in rx.finditer(text):
                self.setFormat(m.start(), m.end() - m.start(), fmt)


class CodeTab(QPlainTextEdit):
    def __init__(self, path: Path, text: str):
        super().__init__()
        self.setObjectName("code")
        self.path = path
        self.setPlainText(text)
        self.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.setTabStopDistance(4 * self.fontMetrics().horizontalAdvance(" "))
        self.highlighter = Highlighter(self.document())
        self.document().setModified(False)

    def goto_line(self, line: int):
        block = self.document().findBlockByLineNumber(max(0, line - 1))
        cursor = QTextCursor(block)
        cursor.select(QTextCursor.LineUnderCursor)
        self.setTextCursor(cursor)
        self.centerCursor()


class EditorTabs(QTabWidget):
    saved = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setTabsClosable(True)
        self.setDocumentMode(True)
        self.tabCloseRequested.connect(self.close_tab)
        QShortcut(QKeySequence.Save, self, activated=self.save_current)

    def open_file(self, path: Path, line: int | None = None) -> bool:
        path = Path(path)
        for i in range(self.count()):
            tab = self.widget(i)
            if tab.path == path:
                self.setCurrentIndex(i)
                if line:
                    tab.goto_line(line)
                return True
        if path.stat().st_size > MAX_BYTES:
            QMessageBox.information(self, "Editor", "Arquivo maior que 2 MB; abra em outro programa.")
            return False
        raw = path.read_bytes()
        if b"\x00" in raw[:8192]:
            QMessageBox.information(self, "Editor", "Este arquivo é binário (imagem, executável...).")
            return False
        tab = CodeTab(path, raw.decode("utf-8", errors="replace"))
        tab.document().modificationChanged.connect(lambda _m, t=tab: self._update_title(t))
        self.addTab(tab, path.name)
        self.setCurrentWidget(tab)
        self.setTabToolTip(self.currentIndex(), str(path))
        if line:
            tab.goto_line(line)
        return True

    def _update_title(self, tab: CodeTab):
        i = self.indexOf(tab)
        if i >= 0:
            self.setTabText(i, ("● " if tab.document().isModified() else "") + tab.path.name)

    def current(self) -> CodeTab | None:
        return self.currentWidget()

    def save_current(self):
        tab = self.current()
        if tab is None:
            return
        with open(tab.path, "w", encoding="utf-8", newline="") as fh:
            fh.write(tab.toPlainText())
        tab.document().setModified(False)
        self.saved.emit(str(tab.path))

    def close_tab(self, index: int):
        tab = self.widget(index)
        if tab.document().isModified():
            answer = QMessageBox.question(self, "Editor", f"Salvar alterações em {tab.path.name}?",
                                          QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
            if answer == QMessageBox.Cancel:
                return
            if answer == QMessageBox.Save:
                self.setCurrentIndex(index)
                self.save_current()
        self.removeTab(index)
        tab.deleteLater()

    def reload_from_disk(self):
        """Depois que o agente mexe nos arquivos, recarrega as abas sem edição pendente."""
        for i in range(self.count()):
            tab = self.widget(i)
            if tab.document().isModified() or not tab.path.exists():
                continue
            text = tab.path.read_text(encoding="utf-8", errors="replace")
            if text != tab.toPlainText():
                pos = tab.textCursor().position()
                tab.setPlainText(text)
                tab.document().setModified(False)
                cursor = tab.textCursor()
                cursor.setPosition(min(pos, len(text)))
                tab.setTextCursor(cursor)
