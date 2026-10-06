from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QListWidget, QLabel, QPlainTextEdit,
    QPushButton, QMessageBox,
)

from app.history.checkpoints import CheckpointStore


class CheckpointHistoryDialog(QDialog):
    """Lista checkpoints e permite restaurar o projeto a um deles."""

    def __init__(self, project_root, parent=None):
        super().__init__(parent)
        self.history = CheckpointStore(project_root)
        self.restored = False
        self.setWindowTitle("Histórico de Checkpoints")
        self.resize(820, 520)

        outer = QHBoxLayout(self)
        left = QVBoxLayout()
        left.addWidget(QLabel("Checkpoints (mais recente primeiro)"))
        self.list = QListWidget()
        self.list.currentRowChanged.connect(self.show_selected)
        left.addWidget(self.list, 1)
        self.restore_btn = QPushButton("Restaurar este checkpoint")
        self.restore_btn.clicked.connect(self.restore_selected)
        left.addWidget(self.restore_btn)
        outer.addLayout(left, 1)

        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        outer.addWidget(self.details, 2)
        self.reload()

    def reload(self):
        self.list.clear()
        self.items = self.history.list()
        for cp in self.items:
            tag = "" if cp.restorable else "  (antigo, só lista)"
            self.list.addItem(f"{cp.timestamp} • {cp.reason} • {cp.file_count} arquivos{tag}")
        if self.items:
            self.list.setCurrentRow(0)
        else:
            self.restore_btn.setEnabled(False)
            self.details.setPlainText("Nenhum checkpoint ainda.")

    def show_selected(self, row):
        if row < 0 or row >= len(self.items):
            return
        cp = self.items[row]
        self.restore_btn.setEnabled(cp.restorable)
        data = self.history.load_raw(cp)
        files = data.get("files", [])
        preview = "\n".join(f"- {f.get('path')} ({f.get('size')} bytes)" for f in files[:200])
        notes = []
        if not cp.restorable:
            notes.append("Formato antigo: guarda só a lista de arquivos, não pode ser restaurado.")
        if not cp.complete:
            notes.append("Incompleto (limite de tamanho): arquivos novos não serão removidos ao restaurar.")
        if data.get("skipped"):
            notes.append(f"Arquivos grandes não copiados: {', '.join(data['skipped'][:10])}")
        self.details.setPlainText(
            f"ID: {cp.id}\nData: {cp.timestamp}\nMotivo: {cp.reason}\nArquivos: {cp.file_count}\n"
            + ("\n" + "\n".join(notes) + "\n" if notes else "")
            + f"\n{preview}"
        )

    def restore_selected(self):
        row = self.list.currentRow()
        if row < 0 or row >= len(self.items):
            return
        cp = self.items[row]
        answer = QMessageBox.question(
            self,
            "Restaurar checkpoint",
            f"Voltar o projeto ao estado de {cp.timestamp} ({cp.reason})?\n\n"
            "Arquivos alterados depois serão sobrescritos e arquivos criados depois "
            "serão removidos. Antes disso é criado um checkpoint "
            "\"antes-de-restaurar\", então esta ação pode ser desfeita.",
        )
        if answer != QMessageBox.Yes:
            return
        try:
            safety = self.history.restore(cp.id)
        except Exception as e:
            QMessageBox.critical(self, "Falha ao restaurar", str(e))
            return
        self.restored = True
        QMessageBox.information(
            self, "Checkpoint restaurado",
            f"Projeto restaurado.\nPara desfazer, restaure o checkpoint {safety.name}.",
        )
        self.reload()
