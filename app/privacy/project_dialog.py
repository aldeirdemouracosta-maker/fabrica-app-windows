
from __future__ import annotations

from PySide6.QtWidgets import QDialog, QVBoxLayout, QCheckBox, QPushButton, QLabel, QMessageBox
from app.privacy.project_policy import ProjectPrivacyPolicy

class ProjectPrivacyDialog(QDialog):
    def __init__(self, store, project_root, parent=None):
        super().__init__(parent)
        self.store = store
        self.project_root = project_root
        self.setWindowTitle("Privacidade do Projeto")
        self.resize(560, 360)

        outer = QVBoxLayout(self)
        outer.addWidget(QLabel(f"Projeto: {project_root}"))

        p = store.load(project_root)
        self.allow_external = QCheckBox("Permitir IA externa neste projeto")
        self.confirm_each = QCheckBox("Confirmar cada chamada externa")
        self.redact = QCheckBox("Remover possíveis segredos antes de enviar")

        self.allow_external.setChecked(p.allow_external_ai)
        self.confirm_each.setChecked(p.confirm_each_external_call)
        self.redact.setChecked(p.redact_secrets)

        outer.addWidget(self.allow_external)
        outer.addWidget(self.confirm_each)
        outer.addWidget(self.redact)

        save = QPushButton("Salvar política do projeto")
        save.clicked.connect(self.save)
        outer.addWidget(save)

    def save(self):
        self.store.save(self.project_root, ProjectPrivacyPolicy(
            allow_external_ai=self.allow_external.isChecked(),
            confirm_each_external_call=self.confirm_each.isChecked(),
            redact_secrets=self.redact.isChecked(),
        ))
        QMessageBox.information(self, "Privacidade", "Política do projeto salva.")
        self.accept()
