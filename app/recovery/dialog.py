
from __future__ import annotations

from pathlib import Path
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QTreeWidget, QTreeWidgetItem, QPushButton,
    QLabel, QMessageBox
)
from PySide6.QtCore import Qt


class RecoveryDialog(QDialog):
    def __init__(self, checker, parent=None):
        super().__init__(parent)
        self.checker = checker
        self.setWindowTitle("Saúde da Configuração / Recovery")
        self.resize(760, 520)

        outer = QVBoxLayout(self)
        outer.addWidget(QLabel(
            "Verifica os arquivos JSON de configuração e permite restaurar o backup anterior."
        ))

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Arquivo", "Status", "Mensagem"])
        outer.addWidget(self.tree, 1)

        btn = QPushButton("Restaurar selecionado")
        btn.clicked.connect(self.restore_selected)
        outer.addWidget(btn)

        self.reload()

    def reload(self):
        self.tree.clear()
        for issue in self.checker.scan():
            item = QTreeWidgetItem([
                Path(issue.path).name,
                issue.status,
                issue.message,
            ])
            item.setData(0, Qt.UserRole, issue.path)
            self.tree.addTopLevelItem(item)

    def restore_selected(self):
        item = self.tree.currentItem()
        if not item:
            QMessageBox.information(self, "Recovery", "Selecione um arquivo de configuração para restaurar.")
            return
        path = Path(item.data(0, Qt.UserRole))
        try:
            self.checker.recover_file(path)
            QMessageBox.information(self, "Recovery", f"Restaurado:\n{path.name}")
            self.reload()
        except Exception as e:
            QMessageBox.warning(self, "Recovery", str(e))
