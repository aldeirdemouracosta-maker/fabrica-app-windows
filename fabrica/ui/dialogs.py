from __future__ import annotations

from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout,
    QGroupBox, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QRadioButton, QVBoxLayout,
)

from fabrica.core.config import Settings
from fabrica.core.secrets import ANTHROPIC_KEY, SecretStore, cloud_key_name
from fabrica.providers import anthropic_provider, local_provider
from fabrica.providers.local_provider import CLOUD_PRESETS, KEY_LINKS, LLAMA_CPP_HINT, LOCAL_SERVERS
from fabrica.ui.tasks import Background

OTHER = "Outro serviço"


class SettingsDialog(QDialog):
    def __init__(self, settings: Settings, secrets: SecretStore, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.secrets = secrets
        self.bg = Background(self)
        self.setWindowTitle("Configurações")
        self.setMinimumWidth(620)
        layout = QVBoxLayout(self)

        # --- Qual IA usar
        which = QGroupBox("Qual IA o agente usa")
        wl = QVBoxLayout(which)
        self.use_claude = QRadioButton("Claude (Anthropic) — o mais capaz; pago por uso")
        self.use_cloud = QRadioButton("Outra API na nuvem — Gemini (plano gratuito), OpenAI, OpenRouter, Groq")
        self.use_local = QRadioButton("Modelo local — Ollama, LM Studio ou llama.cpp (grátis, sem internet)")
        group = QButtonGroup(self)
        for rb in (self.use_claude, self.use_cloud, self.use_local):
            group.addButton(rb)
            wl.addWidget(rb)
        {"local": self.use_local, "cloud": self.use_cloud}.get(settings.provider, self.use_claude).setChecked(True)
        layout.addWidget(which)

        # --- Claude
        self.claude_box = QGroupBox("Claude (Anthropic)")
        cf = QFormLayout(self.claude_box)
        self.claude_model = QComboBox()
        for mid, label in anthropic_provider.MODELS:
            self.claude_model.addItem(label, mid)
        self.claude_model.setCurrentIndex(max(self.claude_model.findData(settings.anthropic_model), 0))
        self.claude_key = self._key_field(ANTHROPIC_KEY, "sk-ant-...")
        cf.addRow("Modelo:", self.claude_model)
        cf.addRow("Chave de API:", self._key_row(self.claude_key, lambda: ANTHROPIC_KEY))
        cf.addRow("", self._link("https://console.anthropic.com/settings/keys"))
        layout.addWidget(self.claude_box)

        # --- Outra nuvem
        self.cloud_box = QGroupBox("Outra API na nuvem")
        nf = QFormLayout(self.cloud_box)
        self.cloud_service = QComboBox()
        self.cloud_service.addItems(list(CLOUD_PRESETS) + [OTHER])
        service = settings.cloud_service if settings.cloud_service in CLOUD_PRESETS else OTHER
        self.cloud_service.setCurrentText(service)
        self.cloud_url = QLineEdit(settings.cloud_base_url)
        self.cloud_model = QComboBox()
        self.cloud_model.setEditable(True)
        self.cloud_model.setCurrentText(settings.cloud_model)
        self.cloud_key = QLineEdit()
        self.cloud_key.setEchoMode(QLineEdit.Password)
        self.cloud_link = QLabel()
        self.cloud_link.setOpenExternalLinks(True)
        self.cloud_link.setObjectName("muted")
        self.cloud_link.setWordWrap(True)
        fetch = QPushButton("Buscar modelos")
        fetch.clicked.connect(self._fetch_cloud_models)
        model_row = QHBoxLayout()
        model_row.addWidget(self.cloud_model, 1)
        model_row.addWidget(fetch)
        nf.addRow("Serviço:", self.cloud_service)
        nf.addRow("Endereço:", self.cloud_url)
        nf.addRow("Chave de API:", self._key_row(self.cloud_key, lambda: cloud_key_name(self._service())))
        nf.addRow("Modelo:", model_row)
        nf.addRow("", self.cloud_link)
        self.cloud_service.currentTextChanged.connect(self._service_changed)
        self._service_changed(service, initial=True)
        layout.addWidget(self.cloud_box)

        # --- Local
        self.local_box = QGroupBox("Modelo local")
        lf = QFormLayout(self.local_box)
        self.local_url = QLineEdit(settings.local_base_url)
        self.local_model = QComboBox()
        self.local_model.setEditable(True)
        self.local_model.setCurrentText(settings.local_model)
        model_row = QHBoxLayout()
        model_row.addWidget(self.local_model, 1)
        fetch = QPushButton("Buscar modelos")
        fetch.clicked.connect(self._fetch_local_models)
        model_row.addWidget(fetch)
        self.local_server = QComboBox()
        self.local_server.addItems(list(LOCAL_SERVERS) + ["Outro endereço"])
        current = next((n for n, u in LOCAL_SERVERS.items() if u == settings.local_base_url.rstrip("/")),
                       "Outro endereço")
        self.local_server.setCurrentText(current)
        self.local_server.currentTextChanged.connect(
            lambda name: name in LOCAL_SERVERS and self.local_url.setText(LOCAL_SERVERS[name]))
        hint = QLabel("Use um modelo com suporte a ferramentas, ex.: qwen3-coder, qwen2.5-coder, llama3.1.\n"
                      + LLAMA_CPP_HINT)
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        lf.addRow("Servidor:", self.local_server)
        lf.addRow("Endereço:", self.local_url)
        lf.addRow("Modelo:", model_row)
        lf.addRow("", hint)
        layout.addWidget(self.local_box)

        # --- Assistente
        ada = QGroupBox("Assistente")
        af = QFormLayout(ada)
        self.assistant_name = QLineEdit(settings.assistant_name)
        self.assistant_name.setMaxLength(24)
        self.assistant_name.setPlaceholderText("Ada")
        af.addRow("Nome da assistente:", self.assistant_name)
        layout.addWidget(ada)

        # --- Segurança e custo
        safety = QGroupBox("Segurança e custo")
        sf = QFormLayout(safety)
        self.redact = QCheckBox("Mascarar senhas e chaves antes de enviar à nuvem")
        self.redact.setChecked(settings.redact_secrets)
        self.budget = QDoubleSpinBox()
        self.budget.setRange(0, 1000)
        self.budget.setDecimals(2)
        self.budget.setPrefix("US$ ")
        self.budget.setSpecialValueText("sem limite")
        self.budget.setValue(settings.daily_budget_usd)
        sf.addRow("", self.redact)
        sf.addRow("Limite de gasto por dia (Claude):", self.budget)
        layout.addWidget(safety)

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Save).setText("Salvar")
        buttons.button(QDialogButtonBox.Cancel).setText("Cancelar")
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        group.buttonToggled.connect(lambda *_: self._show_sections())
        self._show_sections()

    # ------------------------------------------------------------------ campos

    def _key_field(self, name: str, empty_hint: str) -> QLineEdit:
        field = QLineEdit()
        field.setEchoMode(QLineEdit.Password)
        field.setPlaceholderText("Chave salva ✓ (cole outra para trocar)" if self.secrets.get(name) else empty_hint)
        return field

    def _key_row(self, field: QLineEdit, name_fn) -> QHBoxLayout:
        row = QHBoxLayout()
        row.addWidget(field, 1)
        remove = QPushButton("Remover")

        def do_remove():
            self.secrets.delete(name_fn())
            field.clear()
            field.setPlaceholderText("Cole a chave aqui")
            QMessageBox.information(self, "Chave", "Chave removida do cofre do Windows.")

        remove.clicked.connect(do_remove)
        row.addWidget(remove)
        return row

    @staticmethod
    def _link(url: str) -> QLabel:
        lbl = QLabel(f'<a href="{url}">Criar uma chave de API</a> — guardada no cofre do Windows.')
        lbl.setWordWrap(True)
        lbl.setOpenExternalLinks(True)
        lbl.setObjectName("muted")
        return lbl

    def _service(self) -> str:
        return self.cloud_service.currentText()

    def _service_changed(self, service: str, initial: bool = False):
        if service in CLOUD_PRESETS:
            if not initial or not self.cloud_url.text():
                self.cloud_url.setText(CLOUD_PRESETS[service])
            self.cloud_url.setReadOnly(True)
        else:
            self.cloud_url.setReadOnly(False)
            if not initial:
                self.cloud_url.clear()
                self.cloud_url.setPlaceholderText("https://.../v1")
        if not initial:
            self.cloud_model.clear()
        saved = self.secrets.get(cloud_key_name(service))
        self.cloud_key.clear()
        self.cloud_key.setPlaceholderText("Chave salva ✓ (cole outra para trocar)" if saved else
                                          ("AIza..." if service == "Google Gemini" else "Cole a chave aqui"))
        url = KEY_LINKS.get(service)
        extra = " O Gemini tem plano gratuito com limite de uso por minuto/dia." if service == "Google Gemini" else ""
        self.cloud_link.setText((f'<a href="{url}">Criar uma chave de API</a> — ' if url else "")
                                + "guardada no cofre do Windows." + extra)

    def _show_sections(self):
        self.claude_box.setVisible(self.use_claude.isChecked())
        self.cloud_box.setVisible(self.use_cloud.isChecked())
        self.local_box.setVisible(self.use_local.isChecked())
        self.adjustSize()

    # ------------------------------------------------------------ buscar modelos

    def _fetch(self, combo: QComboBox, url: str, key: str | None, title: str, hint: str):
        """Consulta a lista em segundo plano para a janela não travar esperando a rede."""
        button = self.sender()
        if button is not None:
            button.setEnabled(False)
            button.setText("Buscando…")

        def restore():
            if button is not None:
                button.setEnabled(True)
                button.setText("Buscar modelos")

        def done(models):
            restore()
            current = combo.currentText()
            combo.clear()
            combo.addItems(models)
            combo.setCurrentText(current if current in models else (models[0] if models else ""))
            if not models:
                QMessageBox.information(self, title, "Nenhum modelo encontrado.")

        def failed(msg):
            restore()
            QMessageBox.warning(self, title, f"Não consegui consultar {url}.\n{hint}\n\n{msg}")

        self.bg.start(lambda: local_provider.list_models(url, api_key=key), on_done=done, on_error=failed)

    def done(self, result):
        self.bg.wait_all(3000)
        super().done(result)

    def _fetch_local_models(self):
        self._fetch(self.local_model, self.local_url.text().strip(), None, "Modelos locais",
                    "O Ollama/LM Studio está aberto?")

    def _fetch_cloud_models(self):
        typed = self.cloud_key.text().strip()
        problem = self._key_problem(typed, self._service())
        if problem:
            QMessageBox.warning(self, "Chave", problem)
            return
        if not self._unusual_format_ok(typed, self._service()):
            return
        key = typed or self.secrets.get(cloud_key_name(self._service()))
        if not key:
            QMessageBox.information(self, "Modelos", "Cole a chave de API primeiro.")
            return
        if self._key_problem(key, self._service()):
            QMessageBox.warning(self, "Chave", "A chave salva é inválida (parece texto colado por engano). "
                                "Clique em Remover e cole a chave correta.")
            return
        self._fetch(self.cloud_model, self.cloud_url.text().strip(), key, "Modelos",
                    "Confira a chave e a conexão com a internet.")

    # ------------------------------------------------------------------ salvar

    def _key_problem(self, key: str, service: str) -> str | None:
        """Evita salvar texto que não é chave (ex.: um trecho da conversa colado por engano)."""
        if not key:
            return None
        if any(c.isspace() for c in key) or len(key) > 300:
            return ("Isso não parece uma chave de API: tem espaços ou quebras de linha. "
                    "Copie de novo só a chave, no site do serviço, e cole aqui.")
        return None

    def _unusual_format_ok(self, key: str, service: str) -> bool:
        """Formato diferente do habitual só gera uma pergunta: os serviços mudam o formato das chaves."""
        if service == "Google Gemini" and key and not key.startswith(("AIza", "AQ.")):
            answer = QMessageBox.question(
                self, "Chave",
                "Essa chave não tem o formato habitual do Google Gemini (normalmente começa com AIza).\n"
                "Se você copiou do aistudio.google.com/apikey, pode estar certa. Usar mesmo assim?")
            return answer == QMessageBox.Yes
        return True

    def _save(self):
        claude_key = self.claude_key.text().strip()
        cloud_key = self.cloud_key.text().strip()
        for key, service in ((claude_key, "Claude"), (cloud_key, self._service())):
            problem = self._key_problem(key, service)
            if problem:
                QMessageBox.warning(self, "Chave", problem)
                return
        if self.use_cloud.isChecked() and not self._unusual_format_ok(cloud_key, self._service()):
            return
        if self.use_claude.isChecked() and claude_key and not claude_key.startswith("sk-ant-"):
            hint = (" Parece uma chave do Google Gemini: escolha a opção 'Outra API na nuvem'."
                    if claude_key.startswith("AIza") else "")
            QMessageBox.warning(self, "Chave", "A chave do Claude começa com sk-ant-." + hint)
            return
        if self.use_cloud.isChecked():
            listed = [self.cloud_model.itemText(i) for i in range(self.cloud_model.count())]
            chosen = self.cloud_model.currentText().strip()
            if listed and chosen not in listed:
                answer = QMessageBox.question(
                    self, "Modelo", f"'{chosen}' não está na lista de modelos da sua chave.\n"
                    "Ele pode não existir mais. Salvar mesmo assim?")
                if answer != QMessageBox.Yes:
                    return
            if not self.cloud_url.text().strip():
                QMessageBox.warning(self, "Configurações", "Informe o endereço da API.")
                return
            if not self.cloud_model.currentText().strip():
                QMessageBox.warning(self, "Configurações",
                                    "Escolha o modelo: cole a chave e clique em 'Buscar modelos'.")
                return
            if not cloud_key and not self.secrets.get(cloud_key_name(self._service())):
                QMessageBox.warning(self, "Chave", "Cole a chave de API do serviço escolhido.")
                return
        try:
            if claude_key and self.use_claude.isChecked():
                self.secrets.set(ANTHROPIC_KEY, claude_key)
            if cloud_key and self.use_cloud.isChecked():
                self.secrets.set(cloud_key_name(self._service()), cloud_key)
        except Exception as e:
            QMessageBox.critical(self, "Chave", f"Não consegui salvar no cofre do Windows:\n{e}")
            return
        s = self.settings
        s.provider = "local" if self.use_local.isChecked() else "cloud" if self.use_cloud.isChecked() else "anthropic"
        s.anthropic_model = self.claude_model.currentData()
        s.cloud_service = self._service()
        s.cloud_base_url = self.cloud_url.text().strip().rstrip("/")
        s.cloud_model = self.cloud_model.currentText().strip()
        s.local_base_url = self.local_url.text().strip().rstrip("/")
        s.local_model = self.local_model.currentText().strip()
        s.redact_secrets = self.redact.isChecked()
        s.assistant_name = self.assistant_name.text().strip() or "Ada"
        s.daily_budget_usd = self.budget.value()
        self.accept()
