
from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QListWidget, QPushButton, QLabel,
    QLineEdit, QComboBox, QCheckBox, QMessageBox, QFormLayout, QWidget, QDoubleSpinBox
)

from app.ai.profiles import AIProfile
from app.ai.secrets import SecretStore, SecretStoreError

class AISettingsDialog(QDialog):
    def __init__(self, profile_manager, router, parent=None):
        super().__init__(parent)
        self.pm = profile_manager
        self.router = router
        self.setWindowTitle("IA / APIs")
        self.resize(760, 470)

        outer = QHBoxLayout(self)

        left = QVBoxLayout()
        self.list = QListWidget()
        self.list.currentRowChanged.connect(self.load_selected)
        left.addWidget(QLabel("Perfis de IA"))
        left.addWidget(self.list, 1)

        row = QHBoxLayout()
        add_btn = QPushButton("Novo")
        add_btn.clicked.connect(self.new_profile)
        del_btn = QPushButton("Excluir")
        del_btn.clicked.connect(self.delete_profile)
        row.addWidget(add_btn)
        row.addWidget(del_btn)
        left.addLayout(row)

        outer.addLayout(left, 1)

        right_wrap = QWidget()
        right = QVBoxLayout(right_wrap)
        form = QFormLayout()

        self.name = QLineEdit()
        self.provider = QComboBox()
        self.provider.addItem("Ollama local", "ollama")
        self.provider.addItem("API compatível com OpenAI", "openai_compatible")
        self.provider.addItem("Anthropic / Claude", "anthropic")

        self.base_url = QLineEdit()
        self.model = QLineEdit()
        self.requires_key = QCheckBox("Este perfil usa chave de API")
        self.input_cost = QDoubleSpinBox()
        self.input_cost.setRange(0.0, 1000.0)
        self.input_cost.setDecimals(4)
        self.input_cost.setSuffix(" / 1M tokens")
        self.output_cost = QDoubleSpinBox()
        self.output_cost.setRange(0.0, 1000.0)
        self.output_cost.setDecimals(4)
        self.output_cost.setSuffix(" / 1M tokens")

        self.api_key = QLineEdit()
        self.api_key.setEchoMode(QLineEdit.Password)
        self.api_key.setPlaceholderText("Deixe em branco para manter a chave atual")

        form.addRow("Nome:", self.name)
        form.addRow("Tipo:", self.provider)
        form.addRow("Endpoint:", self.base_url)
        model_row = QHBoxLayout()
        model_row.addWidget(self.model, 1)
        discover_btn = QPushButton("Descobrir modelos")
        discover_btn.clicked.connect(self.discover_models)
        model_row.addWidget(discover_btn)
        form.addRow("Modelo:", model_row)
        form.addRow("", self.requires_key)
        form.addRow("Custo entrada (US$):", self.input_cost)
        form.addRow("Custo saída (US$):", self.output_cost)
        form.addRow("API Key:", self.api_key)

        right.addLayout(form)

        info = QLabel(
            "Para uso local, use um servidor compatível com OpenAI (llama.cpp, KoboldCpp, Jan…) "
            "ou o Ollama. Modelo 'auto' usa o modelo carregado no servidor.\n"
            "Para nuvem, marque 'usa chave de API'. A chave é armazenada no cofre "
            "de credenciais do sistema e não no arquivo JSON."
        )
        info.setWordWrap(True)
        right.addWidget(info)

        buttons = QHBoxLayout()
        self.active_btn = QPushButton("Definir como ativo")
        self.active_btn.clicked.connect(self.set_active)
        save_btn = QPushButton("Salvar perfil")
        save_btn.clicked.connect(self.save_profile)
        test_btn = QPushButton("Testar conexão")
        test_btn.clicked.connect(self.test_connection)
        buttons.addWidget(self.active_btn)
        buttons.addWidget(save_btn)
        buttons.addWidget(test_btn)
        right.addLayout(buttons)

        right.addStretch()
        outer.addWidget(right_wrap, 2)

        self.reload()

    def reload(self, selected_id=None):
        active = self.pm.get_active().id
        self.list.clear()
        self.profiles = self.pm.list_profiles()
        active_row = 0
        for i, p in enumerate(self.profiles):
            suffix = "  [ATIVO]" if p.id == active else ""
            self.list.addItem(p.name + suffix)
            if p.id == (selected_id or active):
                active_row = i
        if self.profiles:
            self.list.setCurrentRow(active_row)

    def current_profile(self):
        row = self.list.currentRow()
        if row < 0 or row >= len(self.profiles):
            return None
        return self.profiles[row]

    def load_selected(self, row):
        p = self.current_profile()
        if not p:
            return
        self.name.setText(p.name)
        idx = self.provider.findData(p.provider)
        if idx >= 0:
            self.provider.setCurrentIndex(idx)
        self.base_url.setText(p.base_url)
        self.model.setText(p.model)
        self.requires_key.setChecked(p.requires_key)
        self.input_cost.setValue(getattr(p, 'input_cost_per_million', 0.0))
        self.output_cost.setValue(getattr(p, 'output_cost_per_million', 0.0))
        self.api_key.clear()

    def new_profile(self):
        p = AIProfile.create(
            "Novo perfil",
            "openai_compatible",
            "http://127.0.0.1:8080/v1",
            "auto",
            False
        )
        self.pm.upsert(p)
        self.reload(p.id)

    def save_profile(self):
        p = self.current_profile()
        if not p:
            return
        p.name = self.name.text().strip() or "Perfil"
        p.provider = self.provider.currentData()
        p.base_url = self.base_url.text().strip().rstrip("/")
        p.model = self.model.text().strip()
        p.requires_key = self.requires_key.isChecked()
        p.input_cost_per_million = self.input_cost.value()
        p.output_cost_per_million = self.output_cost.value()
        self.pm.upsert(p)

        secret = self.api_key.text().strip()
        if secret:
            try:
                SecretStore().set(p.id, secret)
            except SecretStoreError as e:
                QMessageBox.warning(self, "Chave", str(e))
                return

        self.reload(p.id)
        QMessageBox.information(self, "IA / APIs", "Perfil salvo.")

    def set_active(self):
        p = self.current_profile()
        if not p:
            return
        self.pm.set_active(p.id)
        self.reload()

    def delete_profile(self):
        p = self.current_profile()
        if not p:
            return
        try:
            SecretStore().delete(p.id)
        except Exception:
            pass
        self.pm.delete(p.id)
        self.reload()

    def discover_models(self):
        p = self.current_profile()
        if not p:
            return

        # Persist visible fields first without forcing key replacement.
        p.name = self.name.text().strip() or "Perfil"
        p.provider = self.provider.currentData()
        p.base_url = self.base_url.text().strip().rstrip("/")
        p.model = self.model.text().strip()
        p.requires_key = self.requires_key.isChecked()
        p.input_cost_per_million = self.input_cost.value()
        p.output_cost_per_million = self.output_cost.value()
        self.pm.upsert(p)

        try:
            models = self.router.discover_models(profile=p)
        except Exception as e:
            QMessageBox.warning(self, "Modelos", f"Falha ao consultar modelos:\n{e}")
            return

        if not models:
            QMessageBox.information(self, "Modelos", "Nenhum modelo encontrado.")
            return

        names = [m.name for m in models]
        from PySide6.QtWidgets import QInputDialog
        selected, ok = QInputDialog.getItem(
            self,
            "Modelos disponíveis",
            "Escolha um modelo:",
            names,
            0,
            False
        )
        if ok and selected:
            self.model.setText(selected)

    def test_connection(self):
        p = self.current_profile()
        if not p:
            return
        self.save_profile()
        ok = self.router._health_profile(p)
        QMessageBox.information(
            self,
            "Teste de conexão",
            f"Perfil: {p.name}\nStatus: {'ONLINE' if ok else 'OFFLINE / FALHA'}"
        )
