
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtGui import QFont, QTextCursor
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPlainTextEdit, QPushButton, QLabel,
    QLineEdit, QMessageBox, QSizePolicy
)

from app.editor.document import DocumentState, load_document
from app.editor.highlighter import CodeHighlighter
from app.editor.search import find_all


class EditorWidget(QWidget):
    save_requested = Signal(object, str)
    ai_requested = Signal(object, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.state: DocumentState | None = None
        self.highlighter = None
        self.search_results = []
        self.search_index = -1

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        bar = QHBoxLayout()
        self.path_label = QLabel("Nenhum arquivo aberto")
        self.path_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.path_label.setMinimumWidth(0)
        self.path_label.setStyleSheet("font-weight:600;")
        bar.addWidget(self.path_label, 1)

        self.search = QLineEdit()
        self.search.setPlaceholderText("Buscar...")
        self.search.setMaximumWidth(240)
        self.search.returnPressed.connect(self.find_next)
        self.search.textChanged.connect(self._search_changed)
        bar.addWidget(self.search)

        prev_btn = QPushButton("◀")
        prev_btn.clicked.connect(self.find_prev)
        next_btn = QPushButton("▶")
        next_btn.clicked.connect(self.find_next)
        bar.addWidget(prev_btn)
        bar.addWidget(next_btn)

        self.save_btn = QPushButton("Salvar")
        self.save_btn.clicked.connect(self._emit_save)
        bar.addWidget(self.save_btn)

        self.ai_btn = QPushButton("Pedir à IA")
        self.ai_btn.clicked.connect(self._emit_ai)
        bar.addWidget(self.ai_btn)

        outer.addLayout(bar)

        self.editor = QPlainTextEdit()
        self.editor.setObjectName("codeEditor")
        font = QFont("Consolas")
        font.setPointSize(10)
        self.editor.setFont(font)
        self.editor.setTabStopDistance(4 * self.editor.fontMetrics().horizontalAdvance(" "))
        self.editor.textChanged.connect(self._on_changed)
        outer.addWidget(self.editor, 1)

        self.status = QLabel("Linha 1, Coluna 1")
        outer.addWidget(self.status)
        self.editor.cursorPositionChanged.connect(self._cursor_changed)

        self.save_btn.setEnabled(False)
        self.ai_btn.setEnabled(False)

    def open_file(self, path: Path):
        state = load_document(path)
        self.state = state
        self.editor.blockSignals(True)
        self.editor.setPlainText(state.current_text)
        self.editor.blockSignals(False)

        self.highlighter = CodeHighlighter(self.editor.document(), path.suffix)
        self.path_label.setText(str(path))
        self.path_label.setToolTip(str(path))
        self.save_btn.setEnabled(False)
        self.ai_btn.setEnabled(True)
        self.search_results = []
        self.search_index = -1
        self._cursor_changed()

    def _on_changed(self):
        if not self.state:
            return
        self.state.current_text = self.editor.toPlainText()
        self.save_btn.setEnabled(self.state.dirty)
        mark = " *" if self.state.dirty else ""
        self.path_label.setText(str(self.state.path) + mark)

    def _emit_save(self):
        if self.state:
            self.save_requested.emit(self.state, self.editor.toPlainText())

    def _emit_ai(self):
        if self.state:
            self.ai_requested.emit(self.state, self.editor.toPlainText())

    def mark_saved(self, text: str):
        if not self.state:
            return
        self.state.original_text = text
        self.state.current_text = text
        self.save_btn.setEnabled(False)
        self.path_label.setText(str(self.state.path))

    def _cursor_changed(self):
        c = self.editor.textCursor()
        self.status.setText(
            f"Linha {c.blockNumber()+1}, Coluna {c.positionInBlock()+1}"
        )

    def _refresh_search(self):
        if not self.state:
            self.search_results = []
            return
        self.search_results = find_all(
            self.editor.toPlainText(),
            self.search.text(),
            case_sensitive=False
        )

    def _search_changed(self, text):
        self.search_results = []
        self.search_index = -1

    def find_next(self):
        self._refresh_search()
        if not self.search_results:
            return
        self.search_index = (self.search_index + 1) % len(self.search_results)
        self._select_search_result()

    def find_prev(self):
        self._refresh_search()
        if not self.search_results:
            return
        self.search_index = (self.search_index - 1) % len(self.search_results) if self.search_index >= 0 else len(self.search_results) - 1
        self._select_search_result()

    def _select_search_result(self):
        result = self.search_results[self.search_index]
        c = self.editor.textCursor()
        c.setPosition(result.start)
        c.setPosition(result.end, QTextCursor.KeepAnchor)
        self.editor.setTextCursor(c)
        self.editor.ensureCursorVisible()
