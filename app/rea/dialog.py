"""Janela de ferramenta REA para Jogos: inventário em modo leitura."""
from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QLabel, QPushButton,
    QPlainTextEdit, QFileDialog, QMessageBox, QHBoxLayout,
)
from app.rea.inspection import inspect_game_image


class GamesREADialog(QDialog):
    def __init__(self, project_root=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("REA para Jogos — análise inicial (somente leitura)")
        self.resize(760, 520)
        self.project_root = Path(project_root) if project_root else None
        self.report = None
        layout = QVBoxLayout(self)
        heading = QLabel("REA PARA JOGOS | BIN / CUE / ISO")
        layout.addWidget(heading)
        description = QLabel(
            "Inspeciona arquivos locais sem modificar a ROM. "
            "Trilhas e índices CUE são identificados; extração de setores e MIPS estão pendentes."
        )
        description.setWordWrap(True)
        layout.addWidget(description)
        toolbar = QHBoxLayout()
        choose = QPushButton("Selecionar ROM / CUE")
        choose.clicked.connect(self.select_image)
        toolbar.addWidget(choose)
        self.export_button = QPushButton("Exportar relatório JSON")
        self.export_button.setEnabled(False)
        self.export_button.clicked.connect(self.export_report)
        toolbar.addWidget(self.export_button)
        layout.addLayout(toolbar)
        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        self.output.setPlainText("Selecione um CUE, BIN ou ISO para inspecionar.")
        layout.addWidget(self.output)
        close = QPushButton("Fechar")
        close.clicked.connect(self.accept)
        layout.addWidget(close)

    def select_image(self):
        directory = str(self.project_root) if self.project_root and self.project_root.is_dir() else ""
        path, _ = QFileDialog.getOpenFileName(
            self, "Selecionar imagem do jogo", directory,
            "Imagens de jogos (*.cue *.bin *.iso);;Todos os arquivos (*)"
        )
        if not path:
            return
        try:
            self.report = inspect_game_image(path)
        except (OSError, ValueError) as error:
            self.report = None
            self.export_button.setEnabled(False)
            QMessageBox.warning(self, "REA para Jogos", str(error))
            return
        self.output.setPlainText(json.dumps(self.report, ensure_ascii=False, indent=2))
        self.export_button.setEnabled(True)

    def export_report(self):
        if self.report is None:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Salvar relatório REA", "rea_jogos_relatorio.json", "JSON (*.json)"
        )
        if path:
            try:
                Path(path).write_text(
                    json.dumps(self.report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
                )
            except OSError as error:
                QMessageBox.warning(self, "REA para Jogos", str(error))
