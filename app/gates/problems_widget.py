from __future__ import annotations
from PySide6.QtCore import Signal, Qt
from PySide6.QtWidgets import QTreeWidget, QTreeWidgetItem

class ProblemsWidget(QTreeWidget):
    problem_activated = Signal(object)
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setHeaderLabels(["Arquivo", "Linha", "Gate", "Mensagem"])
        self.itemDoubleClicked.connect(self._activate)
    def set_problems(self, problems):
        self.clear()
        for p in problems:
            item = QTreeWidgetItem([p.file, str(p.line), p.gate, p.message])
            item.setData(0, Qt.UserRole, p)
            self.addTopLevelItem(item)
    def _activate(self, item, column):
        p = item.data(0, Qt.UserRole)
        if p is not None: self.problem_activated.emit(p)
