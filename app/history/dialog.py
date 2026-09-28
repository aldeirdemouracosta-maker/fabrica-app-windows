from PySide6.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QListWidget, QLabel, QPlainTextEdit
from app.history.checkpoints import CheckpointHistory

class CheckpointHistoryDialog(QDialog):
    def __init__(self, project_root, parent=None):
        super().__init__(parent)
        self.history = CheckpointHistory(project_root)
        self.setWindowTitle("Histórico de Checkpoints")
        self.resize(760, 500)
        outer = QHBoxLayout(self)
        left = QVBoxLayout(); left.addWidget(QLabel("Checkpoints"))
        self.list = QListWidget(); self.list.currentRowChanged.connect(self.show_selected); left.addWidget(self.list,1)
        outer.addLayout(left,1)
        right = QVBoxLayout(); self.details = QPlainTextEdit(); self.details.setReadOnly(True); right.addWidget(self.details,1); outer.addLayout(right,2)
        self.items = self.history.list()
        for cp in self.items: self.list.addItem(f"{cp.timestamp} • {cp.reason} • {cp.file_count} arquivos")
        if self.items: self.list.setCurrentRow(0)
    def show_selected(self,row):
        if row < 0 or row >= len(self.items): return
        cp = self.items[row]; data = self.history.load_raw(cp); files = data.get("files",[])
        preview = "\n".join(f"- {f.get('path')} ({f.get('size')} bytes)" for f in files[:200])
        self.details.setPlainText(f"Timestamp: {cp.timestamp}\nMotivo: {cp.reason}\nProjeto: {cp.project}\nArquivos: {cp.file_count}\n\n{preview}")
