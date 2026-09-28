from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout,
    QGroupBox, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox,
    QPushButton, QRadioButton, QVBoxLayout,
)

from fabrica.agent.history import History, HistoryError
from fabrica.core.config import Settings
from fabrica.core.secrets import ANTHROPIC_KEY, SecretStore
from fabrica.providers import anthropic_provider, local_provider


class SettingsDialog(QDialog):
    def __init__(self, settings: Settings, secrets: SecretStore, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.secrets = secrets
        self.setWindowTitle("Configurações")
        self.setMinimumWidth(560)
        layout = QVBoxLayout(self)

        # --- Qual IA usar
        which = QGroupBox("Qual IA o agente usa")
        wl = QVBoxLayout(which)
        self.use_claude = QRadioButton("Claude na nuvem (mais capaz; pago por uso)")
        self.use_local = QRadioButton("Modelo local — Ollama / LM Studio (grátis, sem internet)")
        group = QButtonGroup(self)
        group.addButton(self.use_claude)
        group.addButton(self.use_local)
        (self.use_local if settings.provider == "local" else self.use_claude).setChecked(True)
        wl.addWidget(self.use_claude)
        wl.addWidget(self.use_local)
        layout.addWidget(which)

        # --- Claude
        claude = QGroupBox("Claude (Anthropic)")
        cf = QFormLayout(claude)
        self.claude_model = QComboBox()
        for mid, label in anthropic_provider.MODELS:
            self.claude_model.addItem(label, mid)
        idx = self.claude_model.findData(settings.anthropic_model)
        self.claude_model.setCurrentIndex(max(idx, 0))
        self.api_key = QLineEdit()
        self.api_key.setEchoMode(QLineEdit.Password)
        has_key = bool(secrets.get(ANTHROPIC_KEY))
        self.api_key.setPlaceholderText("Chave salva ✓ (cole outra para trocar)" if has_key else "sk-ant-...")
        key_row = QHBoxLayout()
        key_row.addWidget(self.api_key, 1)
        remove = QPushButton("Remover")
        remove.clicked.connect(self._remove_key)
        key_row.addWidget(remove)
        link = QLabel('<a href="https://console.anthropic.com/settings/keys">Criar uma chave de API</a>'
                      " — guardada no Gerenciador de Credenciais do Windows.")
        link.setOpenExternalLinks(True)
        link.setObjectName("muted")
        cf.addRow("Modelo:", self.claude_model)
        cf.addRow("Chave de API:", key_row)
        cf.addRow("", link)
        layout.addWidget(claude)

        # --- Local
        local = QGroupBox("Modelo local")
        lf = QFormLayout(local)
        self.local_url = QLineEdit(settings.local_base_url)
        self.local_model = QComboBox()
        self.local_model.setEditable(True)
        self.local_model.setCurrentText(settings.local_model)
        model_row = QHBoxLayout()
        model_row.addWidget(self.local_model, 1)
        fetch = QPushButton("Buscar modelos")
        fetch.clicked.connect(self._fetch_models)
        model_row.addWidget(fetch)
        hint = QLabel("Ollama: http://127.0.0.1:11434/v1 • LM Studio: http://127.0.0.1:1234/v1\n"
                      "Use um modelo com suporte a ferramentas, ex.: qwen3-coder, llama3.1.")
        hint.setObjectName("muted")
        lf.addRow("Endereço:", self.local_url)
        lf.addRow("Modelo:", model_row)
        lf.addRow("", hint)
        layout.addWidget(local)

        # --- Segurança e custo
        safety = QGroupBox("Segurança e custo")
        sf = QFormLayout(safety)
        self.redact = QCheckBox("Mascarar senhas e chaves antes de enviar para a nuvem")
        self.redact.setChecked(settings.redact_secrets)
        self.budget = QDoubleSpinBox()
        self.budget.setRange(0, 1000)
        self.budget.setDecimals(2)
        self.budget.setPrefix("US$ ")
        self.budget.setSpecialValueText("sem limite")
        self.budget.setValue(settings.daily_budget_usd)
        sf.addRow("", self.redact)
        sf.addRow("Limite de gasto por dia:", self.budget)
        layout.addWidget(safety)

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Save).setText("Salvar")
        buttons.button(QDialogButtonBox.Cancel).setText("Cancelar")
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _remove_key(self):
        self.secrets.delete(ANTHROPIC_KEY)
        self.api_key.setPlaceholderText("sk-ant-...")
        QMessageBox.information(self, "Chave", "Chave removida do cofre do Windows.")

    def _fetch_models(self):
        try:
            models = local_provider.list_models(self.local_url.text().strip())
        except Exception as e:
            QMessageBox.warning(self, "Modelos locais",
                                f"Não consegui consultar {self.local_url.text()}.\n"
                                f"O Ollama/LM Studio está aberto?\n\n{e}")
            return
        current = self.local_model.currentText()
        self.local_model.clear()
        self.local_model.addItems(models)
        self.local_model.setCurrentText(current if current in models else (models[0] if models else ""))

    def _save(self):
        key = self.api_key.text().strip()
        if key:
            if not key.startswith("sk-ant-"):
                QMessageBox.warning(self, "Chave", "A chave do Claude começa com sk-ant-.")
                return
            try:
                self.secrets.set(ANTHROPIC_KEY, key)
            except Exception as e:
                QMessageBox.critical(self, "Chave", f"Não consegui salvar no cofre do Windows:\n{e}")
                return
        s = self.settings
        s.provider = "local" if self.use_local.isChecked() else "anthropic"
        s.anthropic_model = self.claude_model.currentData()
        s.local_base_url = self.local_url.text().strip().rstrip("/")
        s.local_model = self.local_model.currentText().strip()
        s.redact_secrets = self.redact.isChecked()
        s.daily_budget_usd = self.budget.value()
        self.accept()


class HistoryDialog(QDialog):
    """Lista as execuções do agente neste projeto e permite desfazer qualquer uma."""

    def __init__(self, project_root: Path, parent=None):
        super().__init__(parent)
        self.history = History(project_root)
        self.setWindowTitle("Histórico de alterações")
        self.resize(640, 440)
        layout = QVBoxLayout(self)
        info = QLabel("Cada execução do agente fica guardada aqui. Desfazer restaura os arquivos "
                      "como estavam antes daquela execução.")
        info.setWordWrap(True)
        info.setObjectName("muted")
        layout.addWidget(info)
        self.list = QListWidget()
        layout.addWidget(self.list, 1)
        row = QHBoxLayout()
        row.addStretch()
        self.undo = QPushButton("Desfazer selecionada")
        self.undo.setObjectName("danger")
        self.undo.clicked.connect(self._rollback)
        close = QPushButton("Fechar")
        close.clicked.connect(self.accept)
        row.addWidget(self.undo)
        row.addWidget(close)
        layout.addLayout(row)
        self.changed = False
        self._reload()

    def _reload(self):
        self.list.clear()
        for e in self.history.entries():
            files = ", ".join(f["path"] for f in e.files[:5]) + ("..." if len(e.files) > 5 else "")
            status = "  [desfeita]" if e.rolled_back else ""
            item = QListWidgetItem(f"{e.id}{status}\n{e.summary[:90]}\n{len(e.files)} arquivo(s): {files}")
            item.setData(Qt.UserRole, e)
            self.list.addItem(item)
        if not self.list.count():
            self.list.addItem("Nenhuma alteração do agente neste projeto ainda.")

    def _rollback(self):
        item = self.list.currentItem()
        entry = item.data(Qt.UserRole) if item else None
        if entry is None:
            return
        newer = [e for e in self.history.entries() if e.id > entry.id and not e.rolled_back]
        warn = ("\n\nAtenção: existem alterações mais novas; desfaça-as primeiro para não "
                "misturar versões.") if newer else ""
        if QMessageBox.question(self, "Desfazer", f"Desfazer a execução {entry.id}?{warn}") != QMessageBox.Yes:
            return
        try:
            restored = self.history.rollback(entry.id)
        except HistoryError as e:
            QMessageBox.warning(self, "Desfazer", str(e))
            return
        self.changed = True
        QMessageBox.information(self, "Desfazer", f"{len(restored)} arquivo(s) restaurado(s).")
        self._reload()
