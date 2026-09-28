from __future__ import annotations

import html
from pathlib import Path

from PySide6.QtCore import QDir, Qt, QThread, QUrl
from PySide6.QtGui import QAction, QDesktopServices, QKeySequence, QShortcut, QTextCursor
from PySide6.QtWidgets import (
    QCheckBox, QFileDialog, QFileSystemModel, QHBoxLayout, QLabel, QMainWindow, QMenu,
    QMessageBox, QPlainTextEdit, QPushButton, QSizePolicy, QSplitter, QTextBrowser, QToolBar,
    QToolButton, QTreeView, QVBoxLayout, QWidget,
)

from fabrica import APP_NAME, APP_VERSION
from fabrica.agent.agent import Agent, system_prompt
from fabrica.agent.history import History, HistoryError
from fabrica.core.config import Settings, SettingsStore
from fabrica.core.secrets import ANTHROPIC_KEY, SecretStore
from fabrica.core.usage import UsageLedger
from fabrica.providers.base import ProviderError
from fabrica.ui.dialogs import HistoryDialog, SettingsDialog
from fabrica.ui.theme import ACCENT, STYLE
from fabrica.ui.worker import AgentWorker

TOOL_LABELS = {
    "list_dir": "Listando", "read_file": "Lendo", "search": "Procurando",
    "write_file": "Salvando", "edit_file": "Editando", "run_command": "Rodando",
}
APPROVAL_TITLES = {
    "write_file": "Permitir salvar este arquivo?",
    "edit_file": "Permitir esta edição?",
    "run_command": "Permitir rodar este comando?",
}

WELCOME = f"""
<h2 style="color:{ACCENT}">Bem-vindo ao {APP_NAME}</h2>
<p>Um agente de programação que trabalha no seu projeto: lê o código, edita, roda os testes e
corrige até terminar. Tudo o que ele muda pode ser desfeito em <b>Desfazer</b>.</p>
<ol>
<li><b>Configurações</b>: cole sua chave do Claude ou escolha um modelo local (Ollama).</li>
<li><b>Abrir projeto</b>: escolha a pasta do projeto.</li>
<li>Descreva a tarefa abaixo e pressione <b>Ctrl+Enter</b>.</li>
</ol>
<p style="color:#9aa1b1">Exemplos: “Crie um site de receitas em HTML nesta pasta.” •
“Rode os testes e corrija o que falhar.” • “Explique como este projeto está organizado.”</p>
"""


class MainWindow(QMainWindow):
    def __init__(self, settings_store: SettingsStore | None = None, secrets: SecretStore | None = None):
        super().__init__()
        self.store = settings_store or SettingsStore()
        self.settings: Settings = self.store.load()
        self.secrets = secrets or SecretStore()
        self.ledger = UsageLedger()
        self.project: Path | None = None
        self.agent: Agent | None = None
        self.thread: QThread | None = None
        self.worker: AgentWorker | None = None
        self._assistant_open = False

        self.setWindowTitle(f"{APP_NAME} {APP_VERSION}")
        self.resize(1320, 840)
        self.setStyleSheet(STYLE)
        self._build_toolbar()
        self._build_body()
        self._refresh_status()

        last = Path(self.settings.last_project) if self.settings.last_project else None
        if last and last.is_dir():
            self.open_project(last)

    # ------------------------------------------------------------------ layout

    def _build_toolbar(self):
        bar = QToolBar()
        bar.setMovable(False)
        self.addToolBar(bar)
        open_act = QAction("📁  Abrir projeto", self)
        open_act.triggered.connect(self.choose_project)
        bar.addAction(open_act)

        self.recent_btn = QToolButton()
        self.recent_btn.setText("Recentes ▾")
        self.recent_btn.setPopupMode(QToolButton.InstantPopup)
        self.recent_menu = QMenu(self)
        self.recent_menu.aboutToShow.connect(self._fill_recent)
        self.recent_btn.setMenu(self.recent_menu)
        bar.addWidget(self.recent_btn)

        bar.addSeparator()
        hist = QAction("↶  Desfazer / Histórico", self)
        hist.triggered.connect(self.open_history)
        bar.addAction(hist)
        folder = QAction("Abrir pasta no Explorer", self)
        folder.triggered.connect(self.open_in_explorer)
        bar.addAction(folder)

        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        bar.addWidget(spacer)
        cfg = QAction("⚙  Configurações", self)
        cfg.triggered.connect(self.open_settings)
        bar.addAction(cfg)

    def _build_body(self):
        splitter = QSplitter()

        # Árvore de arquivos
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(8, 8, 4, 8)
        self.project_label = QLabel("Nenhum projeto aberto")
        self.project_label.setObjectName("title")
        self.project_label.setWordWrap(True)
        ll.addWidget(self.project_label)
        self.fs_model = QFileSystemModel(self)
        self.fs_model.setFilter(QDir.AllEntries | QDir.NoDotAndDotDot | QDir.Hidden)
        self.tree = QTreeView()
        self.tree.setModel(self.fs_model)
        for col in (1, 2, 3):
            self.tree.hideColumn(col)
        self.tree.setHeaderHidden(True)
        self.tree.doubleClicked.connect(self._open_file)
        self.tree.setToolTip("Duplo clique abre o arquivo no programa padrão do Windows.")
        ll.addWidget(self.tree, 1)
        splitter.addWidget(left)

        # Conversa
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(4, 8, 8, 8)
        self.chat = QTextBrowser()
        self.chat.setOpenExternalLinks(True)
        self.chat.setHtml(WELCOME)
        rl.addWidget(self.chat, 1)

        self.prompt = QPlainTextEdit()
        self.prompt.setPlaceholderText("Descreva a tarefa para o agente…  (Ctrl+Enter envia)")
        self.prompt.setFixedHeight(96)
        rl.addWidget(self.prompt)
        QShortcut(QKeySequence("Ctrl+Return"), self.prompt, activated=self.send)

        row = QHBoxLayout()
        self.auto = QCheckBox("Modo automático (editar e rodar comandos sem perguntar)")
        self.auto.setChecked(self.settings.auto_approve)
        self.auto.toggled.connect(self._toggle_auto)
        row.addWidget(self.auto)
        row.addStretch()
        self.new_btn = QPushButton("Nova conversa")
        self.new_btn.clicked.connect(self.new_conversation)
        self.stop_btn = QPushButton("■ Parar")
        self.stop_btn.setObjectName("danger")
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self.stop)
        self.send_btn = QPushButton("Enviar ▶")
        self.send_btn.setObjectName("primary")
        self.send_btn.clicked.connect(self.send)
        for b in (self.new_btn, self.stop_btn, self.send_btn):
            row.addWidget(b)
        rl.addLayout(row)
        splitter.addWidget(right)

        splitter.setSizes([300, 1020])
        self.setCentralWidget(splitter)
        self.status_ai = QLabel()
        self.status_cost = QLabel()
        self.statusBar().addWidget(self.status_ai)
        self.statusBar().addPermanentWidget(self.status_cost)

    # ----------------------------------------------------------------- projeto

    def choose_project(self):
        folder = QFileDialog.getExistingDirectory(self, "Escolha a pasta do projeto",
                                                  self.settings.last_project or str(Path.home()))
        if folder:
            self.open_project(Path(folder))

    def open_project(self, path: Path):
        if self.thread is not None:
            QMessageBox.information(self, "Projeto", "Pare o agente antes de trocar de projeto.")
            return
        self.project = path.resolve()
        self.agent = None
        self.fs_model.setRootPath(str(self.project))
        self.tree.setRootIndex(self.fs_model.index(str(self.project)))
        self.project_label.setText(self.project.name)
        self.project_label.setToolTip(str(self.project))
        self.settings.remember_project(str(self.project))
        self.store.save(self.settings)
        self._system(f"Projeto aberto: {self.project}")

    def _fill_recent(self):
        self.recent_menu.clear()
        for p in self.settings.recent_projects:
            act = self.recent_menu.addAction(p)
            act.triggered.connect(lambda _=False, p=p: self.open_project(Path(p)))
        if not self.settings.recent_projects:
            self.recent_menu.addAction("(vazio)").setEnabled(False)

    def _open_file(self, index):
        path = self.fs_model.filePath(index)
        if Path(path).is_file():
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def open_in_explorer(self):
        if self.project:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.project)))

    # ------------------------------------------------------------ configurações

    def open_settings(self):
        dlg = SettingsDialog(self.settings, self.secrets, self)
        if dlg.exec():
            self.store.save(self.settings)
            self.agent = None  # próxima mensagem usa a nova configuração
            self._refresh_status()
            self._system("Configurações salvas. A próxima mensagem começa uma conversa nova.")

    def _toggle_auto(self, on: bool):
        self.settings.auto_approve = on
        self.store.save(self.settings)
        if self.worker is not None:
            self.worker.auto_approve = on

    def open_history(self):
        if not self.project:
            QMessageBox.information(self, "Histórico", "Abra um projeto primeiro.")
            return
        if self.thread is not None:
            QMessageBox.information(self, "Histórico", "Pare o agente antes de desfazer alterações.")
            return
        dlg = HistoryDialog(self.project, self)
        dlg.exec()
        if dlg.changed:
            self._system("Alteração desfeita. O agente não sabe disso: comece uma Nova conversa "
                         "ou avise-o na próxima mensagem.")

    def _refresh_status(self):
        s = self.settings
        if s.provider == "local":
            self.status_ai.setText(f"IA: modelo local {s.local_model} (sem custo, nada sai do PC)")
        else:
            key = "chave ✓" if self.secrets.get(ANTHROPIC_KEY) else "sem chave — abra Configurações"
            self.status_ai.setText(f"IA: Claude {s.anthropic_model} ({key})")
        spent = self.ledger.spent_today()
        limit = f" de US$ {s.daily_budget_usd:.2f}" if s.daily_budget_usd else ""
        self.status_cost.setText(f"Gasto hoje: US$ {spent:.4f}{limit}")

    # ------------------------------------------------------------------- agente

    def _make_agent(self) -> Agent:
        from fabrica.providers.anthropic_provider import AnthropicProvider
        from fabrica.providers.local_provider import LocalProvider

        s = self.settings
        prompt = system_prompt(self.project)
        if s.provider == "local":
            provider = LocalProvider(s.local_base_url, s.local_model, prompt)
        else:
            provider = AnthropicProvider(self.secrets.get(ANTHROPIC_KEY) or "", s.anthropic_model, prompt)
        return Agent(provider, self.project, redact_secrets=s.redact_secrets,
                     ledger=self.ledger, daily_budget_usd=s.daily_budget_usd)

    def send(self):
        if self.thread is not None:
            return
        text = self.prompt.toPlainText().strip()
        if not text:
            return
        if not self.project:
            QMessageBox.information(self, "Agente", "Abra a pasta do projeto primeiro (📁 Abrir projeto).")
            return
        if self.agent is None:
            try:
                self.agent = self._make_agent()
            except ProviderError as e:
                QMessageBox.warning(self, "Agente", str(e))
                self.open_settings()
                return

        self.prompt.clear()
        self._user(text)
        self._set_busy(True)
        self.thread = QThread(self)
        self.worker = AgentWorker(self.agent, text, self.auto.isChecked())
        self.worker.moveToThread(self.thread)
        self.thread.started.connect(self.worker.run)
        self.worker.text.connect(self._assistant_text)
        self.worker.tool.connect(self._tool)
        self.worker.tool_result.connect(self._tool_result)
        self.worker.notice.connect(self._system)
        self.worker.approval_needed.connect(self._approval)
        self.worker.finished.connect(self._finished)
        self.worker.finished.connect(self.thread.quit)
        self.thread.finished.connect(self._cleanup)
        self.thread.start()

    def stop(self):
        if self.worker is not None:
            self.stop_btn.setEnabled(False)
            self._system("Parando…")
            self.worker.stop()

    def new_conversation(self):
        if self.thread is not None:
            return
        self.agent = None
        self.chat.setHtml(WELCOME if not self.project else "")
        if self.project:
            self._system(f"Nova conversa em {self.project}")

    def _set_busy(self, busy: bool):
        self.send_btn.setEnabled(not busy)
        self.new_btn.setEnabled(not busy)
        self.stop_btn.setEnabled(busy)
        self.prompt.setReadOnly(busy)

    def _approval(self, name: str, detail: str):
        box = QMessageBox(self)
        box.setWindowTitle("O agente pede permissão")
        box.setIcon(QMessageBox.Question)
        box.setText(APPROVAL_TITLES.get(name, f"Permitir {name}?"))
        box.setInformativeText(detail.splitlines()[0] if detail else "")
        if "\n" in detail:
            box.setDetailedText(detail)
        allow = box.addButton("Permitir", QMessageBox.AcceptRole)
        box.addButton("Recusar", QMessageBox.RejectRole)
        box.exec()
        if self.worker is not None:
            self.worker.answer(box.clickedButton() is allow)

    def _finished(self, result):
        self._assistant_open = False
        if result.error:
            self._error(result.error)
        if result.change_id:
            files = ", ".join(result.changed_files[:6]) + ("…" if len(result.changed_files) > 6 else "")
            self._system(f"{len(result.changed_files)} arquivo(s) alterado(s): {files}. "
                         "Para voltar atrás: ↶ Desfazer / Histórico.")
        tokens = result.input_tokens + result.output_tokens
        cost = f" • US$ {result.cost_usd:.4f}" if result.cost_usd else ""
        self._system(f"{result.steps} etapa(s) • {tokens:,} tokens{cost}".replace(",", "."))
        self._refresh_status()

    def _cleanup(self):
        self._set_busy(False)
        if self.worker is not None:
            self.worker.deleteLater()
        if self.thread is not None:
            self.thread.deleteLater()
        self.worker = None
        self.thread = None
        self.prompt.setFocus()

    # -------------------------------------------------------------- transcrição

    def _append_html(self, fragment: str):
        self.chat.moveCursor(QTextCursor.End)
        self.chat.insertHtml(fragment)
        self.chat.moveCursor(QTextCursor.End)
        self.chat.ensureCursorVisible()

    def _user(self, text: str):
        self._assistant_open = False
        body = html.escape(text).replace("\n", "<br>")
        self._append_html(f'<br><div style="background:#262a33;padding:8px"><b>Você:</b> {body}</div><br>')

    def _assistant_text(self, delta: str):
        if not delta:
            return
        if not self._assistant_open:
            self._append_html(f'<br><b style="color:{ACCENT}">Agente:</b> ')
            self._assistant_open = True
        self.chat.moveCursor(QTextCursor.End)
        self.chat.insertPlainText(delta)
        self.chat.ensureCursorVisible()

    def _tool(self, name: str, detail: str):
        self._assistant_open = False
        label = TOOL_LABELS.get(name, name)
        self._append_html(f'<br><span style="color:#7fb3d5">⚙ {label}:</span> '
                          f'<code>{html.escape(detail[:300])}</code>')

    def _tool_result(self, name: str, ok: bool, output: str):
        if not ok:
            first = output.splitlines()[0] if output else "falhou"
            self._append_html(f'<br><span style="color:#e5645c">  ✖ {html.escape(first[:300])}</span>')
        elif name == "run_command":
            last = output.strip().splitlines()[-1] if output.strip() else ""
            color = "#5fb37a" if last.endswith(": 0]") else "#e5645c"
            self._append_html(f'<br><span style="color:{color}">  {html.escape(last)}</span>')

    def _system(self, text: str):
        self._assistant_open = False
        self._append_html(f'<br><i style="color:#9aa1b1">{html.escape(text)}</i>')

    def _error(self, text: str):
        self._assistant_open = False
        self._append_html(f'<br><b style="color:#e5645c">Erro:</b> {html.escape(text)}')

    def closeEvent(self, event):
        if self.worker is not None:
            if QMessageBox.question(self, "Sair", "O agente ainda está trabalhando. Parar e sair?") != QMessageBox.Yes:
                event.ignore()
                return
            self.worker.stop()
            self.thread.quit()
            self.thread.wait(5000)
        event.accept()
