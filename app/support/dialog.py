
from __future__ import annotations

from pathlib import Path
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QLabel, QPushButton, QPlainTextEdit,
    QFileDialog, QMessageBox
)

from app.support.bundle import SupportBundleBuilder


class SupportDialog(QDialog):
    def __init__(self, app_root, paths=None, parent=None, state_root=None):
        super().__init__(parent)
        self.app_root = Path(app_root)
        self.paths = paths
        self.state_root = Path(state_root) if state_root else self.app_root
        self.setWindowTitle("Suporte / Diagnóstico")
        self.resize(700, 500)

        outer = QVBoxLayout(self)
        outer.addWidget(QLabel(
            "Gera um ZIP de suporte com informações técnicas seguras.\n"
            "O pacote não inclui projetos, prompts, respostas ou chaves de API."
        ))

        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setPlainText(
            "Incluído:\n"
            "- resumo do sistema;\n"
            "- resultados de validação;\n"
            "- ambiente coletado;\n"
            "- histórico de benchmark local;\n"
            "- metadados da versão.\n\n"
            "Excluído:\n"
            "- workspace/projetos;\n"
            "- API keys;\n"
            "- prompts/respostas;\n"
            "- configurações sensíveis."
        )
        outer.addWidget(self.preview, 1)

        btn = QPushButton("Gerar ZIP de suporte")
        btn.clicked.connect(self.generate_bundle)
        outer.addWidget(btn)

    def generate_bundle(self):
        out_dir = self.paths.support_dir if self.paths else self.app_root / "support"
        default = str(out_dir / "fabrica-app-support.zip")
        filename, _ = QFileDialog.getSaveFileName(
            self,
            "Salvar pacote de suporte",
            default,
            "ZIP (*.zip)"
        )
        if not filename:
            return

        builder = SupportBundleBuilder(
            self.app_root,
            state_root=self.state_root,
            config_dir=self.paths.config_dir if self.paths else None,
            logs_dir=self.paths.logs_dir if self.paths else None,
        )
        result = builder.build(Path(filename))
        QMessageBox.information(
            self,
            "Pacote de suporte",
            f"Pacote criado com {result.files_added} arquivos:\n{result.zip_path}"
        )
