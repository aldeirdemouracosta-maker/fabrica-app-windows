"""Lista as sessões do agente do projeto: ver, exportar relatório e retomar."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (
    QDialog, QFileDialog, QHBoxLayout, QListWidget, QMessageBox, QPlainTextEdit,
    QPushButton, QSplitter, QVBoxLayout,
)

from app.agent.sessions_log import LABELS, list_sessions, resume_goal, to_markdown


class AgentSessionsDialog(QDialog):
    def __init__(self, project_root, parent=None):
        super().__init__(parent)
        self.project_root = Path(project_root)
        self.resume_with = None
        self.setWindowTitle("Sessões do agente")
        self.resize(900, 560)
        outer = QVBoxLayout(self)
        split = QSplitter()
        self.list = QListWidget()
        self.list.currentRowChanged.connect(self._show)
        split.addWidget(self.list)
        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        split.addWidget(self.text)
        split.setSizes([320, 580])
        outer.addWidget(split, 1)
        row = QHBoxLayout()
        self.export_btn = QPushButton("Exportar relatório (.md, segredos mascarados)")
        self.export_btn.clicked.connect(self.export)
        self.resume_btn = QPushButton("Retomar esta sessão")
        self.resume_btn.clicked.connect(self.resume)
        row.addWidget(self.export_btn)
        row.addWidget(self.resume_btn)
        outer.addLayout(row)
        self.sessions = list_sessions(self.project_root)
        for s in self.sessions:
            self.list.addItem(f"{s.get('when')} • {LABELS.get(s.get('status'), s.get('status'))} • "
                              f"{(s.get('goal') or '')[:50]}")
        has = bool(self.sessions)
        self.export_btn.setEnabled(has)
        self.resume_btn.setEnabled(has)
        if has:
            self.list.setCurrentRow(0)
        else:
            self.text.setPlainText("Nenhuma sessão do agente neste projeto ainda.")

    def _current(self):
        row = self.list.currentRow()
        return self.sessions[row] if 0 <= row < len(self.sessions) else None

    def _show(self, _row):
        s = self._current()
        if s:
            self.text.setPlainText(to_markdown(s, redact=False))

    def export(self):
        s = self._current()
        if not s:
            return
        default = str(Path.home() / f"fabrica-sessao-{s.get('id', 'x')}.md")
        path, _ = QFileDialog.getSaveFileName(self, "Exportar relatório", default, "Markdown (*.md)")
        if path:
            Path(path).write_text(to_markdown(s), encoding="utf-8")
            QMessageBox.information(self, "Relatório", f"Relatório salvo em:\n{path}")

    def resume(self):
        s = self._current()
        if s:
            self.resume_with = (resume_goal(s), bool(s.get("green_mode")))
            self.accept()
