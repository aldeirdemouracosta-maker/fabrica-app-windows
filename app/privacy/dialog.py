
from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QGroupBox, QRadioButton, QCheckBox,
    QPushButton, QLabel, QMessageBox
)

from app.privacy.global_mode import GlobalAIMode

class PrivacyModeDialog(QDialog):
    def __init__(self, manager, parent=None):
        super().__init__(parent)
        self.manager = manager
        self.setWindowTitle("Modo Global de IA e Privacidade")
        self.resize(620, 420)

        outer = QVBoxLayout(self)

        group = QGroupBox("Modo global")
        gl = QVBoxLayout(group)

        self.offline = QRadioButton("100% Offline — nunca usar API externa")
        self.hybrid = QRadioButton("Híbrido — local por padrão, cloud quando permitido")
        self.cloud = QRadioButton("Cloud — permite priorizar APIs externas")
        gl.addWidget(self.offline)
        gl.addWidget(self.hybrid)
        gl.addWidget(self.cloud)
        outer.addWidget(group)

        self.confirm = QCheckBox("Confirmar antes de qualquer chamada externa")
        self.redact = QCheckBox("Remover possíveis segredos antes de enviar para API externa")
        outer.addWidget(self.confirm)
        outer.addWidget(self.redact)

        note = QLabel(
            "O modo 100% Offline bloqueia perfis que exigem chave. "
            "O modo Híbrido respeita as políticas de tarefa/projeto. "
            "A opção de redaction procura padrões comuns de chaves e tokens."
        )
        note.setWordWrap(True)
        outer.addWidget(note)

        save = QPushButton("Salvar modo")
        save.clicked.connect(self.save)
        outer.addWidget(save)

        cfg = self.manager.load()
        {"offline": self.offline, "hybrid": self.hybrid, "cloud": self.cloud}[cfg.mode].setChecked(True)
        self.confirm.setChecked(cfg.confirm_external_calls)
        self.redact.setChecked(cfg.redact_secrets)

    def save(self):
        mode = "offline" if self.offline.isChecked() else "cloud" if self.cloud.isChecked() else "hybrid"
        self.manager.save(GlobalAIMode(
            mode=mode,
            confirm_external_calls=self.confirm.isChecked(),
            redact_secrets=self.redact.isChecked(),
        ))
        QMessageBox.information(self, "Privacidade", "Modo global salvo.")
        self.accept()
