"""Janela principal no layout do mockup aprovado: cabeçalho, menu lateral, páginas e assistente."""

from __future__ import annotations

import html
import platform
import shutil
import time
from pathlib import Path

from PySide6.QtCore import QDir, Qt, QThread, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QIcon, QKeySequence, QPixmap, QShortcut, QTextCursor
from PySide6.QtWidgets import (
    QAbstractItemView, QButtonGroup, QCheckBox, QComboBox, QFileDialog, QFileSystemModel, QFrame,
    QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QMainWindow, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea, QSplitter, QStackedWidget,
    QTableWidget, QTableWidgetItem, QTabWidget, QTextBrowser, QTreeView, QVBoxLayout, QWidget,
)

from fabrica import APP_NAME, APP_VERSION
from fabrica.agent.agent import Agent, system_prompt
from fabrica.agent.history import History, HistoryError
from fabrica.agent.tools import ToolBox
from fabrica.core import checks as checks_mod
from fabrica.core import sysinfo
from fabrica.core.config import APPROVAL_MODES, Settings, SettingsStore, data_dir
from fabrica.core.secrets import ANTHROPIC_KEY, SecretStore, cloud_key_name
from fabrica.core.usage import UsageLedger
from fabrica.core.workspace import WorkspaceError, export_zip, import_zip, inspect_project, projects_dir
from fabrica.providers.base import ProviderError
from fabrica.ui import theme
from fabrica.ui.dialogs import SettingsDialog
from fabrica.ui.editor import EditorTabs
from fabrica.ui.git_page import GitPage
from fabrica.ui.pages import SUGGEST_PROMPT, FeaturePages
from fabrica.ui.studio_page import StudioPage
from fabrica.ui.tasks import Background
from fabrica.ui.widgets import Banner, Card, ScoreRing, StatusRow, dot_label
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
QUICK_ACTIONS = {
    "Analisar projeto": "Analise este projeto: como está organizado, riscos, o que está incompleto e "
                        "próximos passos recomendados. Não altere arquivos.",
    "Corrigir erros": "Rode as verificações e os testes do projeto, encontre o que está falhando e corrija. "
                      "Ao final, rode de novo para confirmar.",
    "Gerar interface": "Crie ou melhore a interface do usuário deste projeto, mantendo a arquitetura e "
                       "sem remover funcionalidades. Mostre o que mudou.",
    "Explicar código": "Explique de forma didática o arquivo {file}: o que faz, como funciona, riscos e "
                       "pontos de melhoria. Não altere arquivos.",
    "Sugestões": SUGGEST_PROMPT,
}
READ_ONLY_ACTIONS = {"Analisar projeto", "Explicar código", "Sugestões"}
NAV = [
    ("inicio", "⌂", "Início"), ("projeto", "▤", "Projeto"), ("conclusao", "◔", "Conclusão"),
    ("agente", "✦", "Agente IA"), ("studio", "✎", "Mockups e UI"), ("pendencias", "☑", "Pendências"),
    ("atualizar", "⟳", "Atualizar Build"), ("git", "⎇", "Git e GitHub"), ("analise", "⛊", "Segurança"),
    ("seguranca", "⛨", "Execução Segura"),
    ("alteracoes", "↺", "Alterações"), ("editor", "⌨", "Editor de Código"), ("gates", "✓", "Gates e Testes"),
    ("sistema", "⚙", "Sistema"), ("config", "☰", "Configuração"),
]
PLAN_ICONS = {"concluido": ("✔", theme.GREEN), "em_andamento": ("◐", theme.ACCENT), "pendente": ("○", theme.MUTED)}


def _label(text: str, name: str | None = None, wrap: bool = False) -> QLabel:
    lbl = QLabel(text)
    if name:
        lbl.setObjectName(name)
    lbl.setWordWrap(wrap)
    return lbl


class MainWindow(FeaturePages, GitPage, StudioPage, QMainWindow):
    def __init__(self, settings_store: SettingsStore | None = None, secrets: SecretStore | None = None):
        super().__init__()
        self.store = settings_store or SettingsStore()
        self.settings: Settings = self.store.load()
        self.secrets = secrets or SecretStore()
        self.ledger = UsageLedger()
        self.bg = Background(self)
        self.project: Path | None = None
        self.info = None
        self.agent: Agent | None = None
        self.thread: QThread | None = None
        self.worker: AgentWorker | None = None
        self.gates_job = None
        self.gates_toolbox: ToolBox | None = None
        self.gate_results: dict[str, checks_mod.CheckResult] = {}
        self.problems: list[checks_mod.Problem] = []
        self.activity: list[tuple[float, str, str]] = []
        self._assistant_open = False
        self._ai_online: bool | None = None
        self._gpu: float | None = None
        self._current_nav = "inicio"
        self._busy_since = 0.0
        self._phase_since = 0.0
        self._phase = ""
        self._pending_text = ""
        self._local_loaded = False
        self._ollama_note = ""
        self._init_features()
        self._init_git()
        self._init_studio()

        self.setWindowTitle(f"{APP_NAME} {APP_VERSION}")
        self.setWindowIcon(QIcon(str(theme.ASSETS / "logo.png")))
        self.resize(1600, 940)
        self.setStyleSheet(theme.STYLE)

        self.fs_model = QFileSystemModel(self)
        self.fs_model.setFilter(QDir.AllEntries | QDir.NoDotAndDotDot)
        self.fs_model.setNameFilterDisables(False)

        root = QWidget()
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self._build_header())
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        body.addWidget(self._build_sidebar())
        self.pages = QStackedWidget()
        body.addWidget(self.pages, 1)
        assistant = _scrollable(self._build_assistant(), horizontal=False)
        assistant.setFixedWidth(392)
        body.addWidget(assistant)
        outer.addLayout(body, 1)
        outer.addWidget(self._build_statusbar())
        self.setCentralWidget(root)

        self.page_index = {}
        for key, builder in (("inicio", self._page_home), ("projeto", self._page_project),
                             ("conclusao", self._page_conclusion), ("seguranca", self._page_safety),
                             ("alteracoes", self._page_changes), ("editor", self._page_editor),
                             ("gates", self._page_gates), ("sistema", self._page_system),
                             ("agente", self._page_agent), ("pendencias", self._page_pending),
                             ("atualizar", self._page_update), ("analise", self._page_security),
                             ("git", self._page_git), ("studio", self._page_studio)):
            self.page_index[key] = self.pages.addWidget(_scrollable(builder()))
        self.go("inicio")

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(2000)
        self.busy_timer = QTimer(self)
        self.busy_timer.timeout.connect(self._update_busy)
        self.flush_timer = QTimer(self)
        self.flush_timer.setInterval(60)
        self.flush_timer.timeout.connect(self._flush_text)
        self.slow_timer = QTimer(self)
        self.slow_timer.timeout.connect(self._slow_tick)
        self.slow_timer.start(15000)
        self._tick()
        self._slow_tick()
        self._refresh_all()

        self.log("[INFO] Fábrica App iniciado.")
        last = Path(self.settings.last_project) if self.settings.last_project else None
        if last and last.is_dir():
            self.open_project(last)
        else:
            self.log("[INFO] Abra ou importe um projeto para começar.")

    # ================================================================= cabeçalho

    def _build_header(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("header")
        bar.setFixedHeight(66)
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(16, 6, 16, 6)
        logo = QLabel()
        logo.setPixmap(QPixmap(str(theme.ASSETS / "logo.png")).scaled(46, 46, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        lay.addWidget(logo)
        brand = QVBoxLayout()
        brand.setSpacing(0)
        brand.addWidget(_label("FÁBRICA - APP", "brand"))
        brand.addWidget(_label("AI SOFTWARE ENGINEERING", "brandSub"))
        lay.addLayout(brand)
        sep = QFrame()
        sep.setFrameShape(QFrame.VLine)
        sep.setStyleSheet(f"color: {theme.BORDER};")
        lay.addSpacing(14)
        lay.addWidget(sep)
        lay.addSpacing(14)
        lay.addWidget(_label("IDEIAS EM APLICATIVOS REAIS\nCOM AGENTE DE IA", "tagline"))
        lay.addStretch()

        self.ai_pill = QLabel()
        self.ai_pill.setStyleSheet(f"background: #0b2233; border: 1px solid {theme.BORDER}; border-radius: 8px; padding: 6px 12px;")
        lay.addWidget(self.ai_pill)
        lay.addSpacing(12)
        self.cpu_lbl = _label("")
        self.gpu_lbl = _label("")
        self.ram_lbl = _label("")
        for w in (self.cpu_lbl, self.gpu_lbl, self.ram_lbl):
            w.setStyleSheet("padding: 0 10px;")
            lay.addWidget(w)
        for icon, text, fn in (("⚙", "Config", self.open_settings), ("?", "Ajuda", self.open_help)):
            b = QPushButton(f"{icon}\n{text}")
            b.setObjectName("icon")
            b.clicked.connect(fn)
            lay.addWidget(b)
        return bar

    # ============================================================ menu lateral

    def _build_sidebar(self) -> QFrame:
        side = QFrame()
        side.setObjectName("sidebar")
        side.setFixedWidth(220)
        lay = QVBoxLayout(side)
        lay.setContentsMargins(10, 12, 10, 12)
        lay.setSpacing(4)
        self.nav_group = QButtonGroup(self)
        self.nav_buttons = {}
        nav = QWidget()
        nav_lay = QVBoxLayout(nav)
        nav_lay.setContentsMargins(0, 0, 0, 0)
        nav_lay.setSpacing(4)
        for key, icon, text in NAV:
            b = QPushButton(f"{icon}   {text}")
            b.setObjectName("nav")
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, k=key: self.go(k))
            self.nav_group.addButton(b)
            self.nav_buttons[key] = b
            nav_lay.addWidget(b)
        nav_lay.addStretch()
        lay.addWidget(_scrollable(nav, horizontal=False), 1)
        card = Card()
        logo = QLabel()
        logo.setPixmap(QPixmap(str(theme.ASSETS / "logo.png")).scaled(38, 38, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        row = QHBoxLayout()
        row.addWidget(logo)
        row.addWidget(_label("<b>FÁBRICA</b><br><span style='color:#7fa6bb'>APP</span>"))
        row.addStretch()
        card.body.addLayout(row)
        quote = _label("“Projetos inacabados também merecem um final.”", wrap=True)
        quote.setStyleSheet("font-size: 10.5pt;")
        card.body.addWidget(quote)
        card.body.addWidget(_label(f"v{APP_VERSION}", "muted"), alignment=Qt.AlignCenter)
        lay.addWidget(card)
        return side

    def go(self, key: str):
        if key == "config":
            self.open_settings()
            self.nav_buttons[self._current_nav].setChecked(True)
            return
        self._current_nav = key
        self.nav_buttons[key].setChecked(True)
        self.pages.setCurrentIndex(self.page_index[key])
        if key == "alteracoes":
            self._reload_changes()
        elif key == "sistema":
            self._refresh_system()
        elif key == "agente":
            self.big_prompt.setFocus()
        elif key == "pendencias" and not self.pending_items:
            self.refresh_pending()
        elif key == "git":
            self.refresh_git()
        elif key == "studio":
            self.refresh_mockups()

    # ================================================================ assistente

    def _build_assistant(self) -> QWidget:
        wrap = QWidget()
        wrap.setFixedWidth(380)
        lay = QVBoxLayout(wrap)
        lay.setContentsMargins(8, 10, 12, 10)
        lay.setSpacing(10)

        card = Card("ASSISTENTE IA", "▣")
        self.online_lbl = QLabel()
        card.head.addWidget(self.online_lbl)
        intro = QHBoxLayout()
        avatar = QLabel()
        avatar.setPixmap(QPixmap(str(theme.ASSETS / "avatar.png")).scaled(56, 56, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        avatar.setAlignment(Qt.AlignTop)
        intro.addWidget(avatar)
        bubble = _label("Olá! Sou a Fábrica Intelligence. Posso analisar seu projeto, corrigir problemas, "
                        "escrever código, rodar testes e explicar tudo. Por onde vamos começar?", wrap=True)
        bubble.setStyleSheet(f"background: #0b2437; border: 1px solid #1a557a; border-radius: 10px; padding: 10px;")
        intro.addWidget(bubble, 1)
        card.body.addLayout(intro)

        grid = QGridLayout()
        icons = {"Analisar projeto": "👤", "Corrigir erros": "🛠", "Gerar interface": "🖼", "Explicar código": "💬",
                 "Sugestões": "💡"}
        for i, name in enumerate(QUICK_ACTIONS):
            b = QPushButton(f"{icons[name]}  {name}")
            b.setObjectName("action")
            b.clicked.connect(lambda _=False, n=name: self.quick_action(n))
            grid.addWidget(b, i // 2, i % 2)
        b = QPushButton("☑  Pendências")
        b.setObjectName("action")
        b.clicked.connect(lambda: self.go("pendencias"))
        grid.addWidget(b, len(QUICK_ACTIONS) // 2, len(QUICK_ACTIONS) % 2)
        card.body.addLayout(grid)

        self.plan_box = QLabel()
        self.plan_box.setWordWrap(True)
        self.plan_box.setTextFormat(Qt.RichText)
        self.plan_box.setStyleSheet(f"background: #081623; border: 1px solid {theme.BORDER}; border-radius: 8px; padding: 8px;")
        self.plan_box.hide()
        card.body.addWidget(self.plan_box)

        self.chat = QTextBrowser()
        self.chat.setOpenExternalLinks(True)
        card.body.addWidget(self.chat, 1)
        self.busy_lbl = QLabel()
        self.busy_lbl.setWordWrap(True)
        self.busy_lbl.setStyleSheet(f"color: {theme.ACCENT}; background: transparent;")
        self.busy_lbl.hide()
        card.body.addWidget(self.busy_lbl)

        mode_row = QHBoxLayout()
        mode_row.addWidget(_label("Modo:", "muted"))
        self.mode_combo = QComboBox()
        for key, text in APPROVAL_MODES.items():
            self.mode_combo.addItem(text.split(" — ")[0], key)
            self.mode_combo.setItemData(self.mode_combo.count() - 1, text, Qt.ToolTipRole)
        self.mode_combo.setCurrentIndex(self.mode_combo.findData(self.settings.approval_mode))
        self.mode_combo.currentIndexChanged.connect(self._mode_changed)
        mode_row.addWidget(self.mode_combo, 1)
        card.body.addLayout(mode_row)

        self.prompt = QPlainTextEdit()
        self.prompt.setPlaceholderText("Digite sua mensagem...  (Ctrl+Enter envia)")
        self.prompt.setFixedHeight(70)
        QShortcut(QKeySequence("Ctrl+Return"), self.prompt, activated=self.send)
        in_row = QHBoxLayout()
        in_row.addWidget(self.prompt, 1)
        self.send_btn = QPushButton("➤")
        self.send_btn.setObjectName("send")
        self.send_btn.setToolTip("Enviar (Ctrl+Enter)")
        self.send_btn.setFixedSize(46, 70)
        self.send_btn.clicked.connect(self.send)
        in_row.addWidget(self.send_btn)
        card.body.addLayout(in_row)
        ctl = QHBoxLayout()
        self.stop_btn = QPushButton("■ Parar")
        self.stop_btn.setObjectName("danger")
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self.stop)
        self.new_btn = QPushButton("Nova conversa")
        self.new_btn.clicked.connect(self.new_conversation)
        ctl.addWidget(self.new_btn)
        ctl.addStretch()
        ctl.addWidget(self.stop_btn)
        card.body.addLayout(ctl)
        st = QHBoxLayout()
        self.side_save_btn = QPushButton("💾 Salvar")
        self.side_save_btn.setToolTip("Salva conversa, plano e fila de tarefas para retomar depois")
        self.side_save_btn.clicked.connect(lambda: self.save_project_state())
        self.side_resume_btn = QPushButton("▶ Retomar")
        self.side_resume_btn.setToolTip("Continua o trabalho salvo: fila pendente ou conversa anterior")
        self.side_resume_btn.clicked.connect(self.resume_project)
        self.side_state_lbl = _label("", "muted")
        st.addWidget(self.side_save_btn)
        st.addWidget(self.side_resume_btn)
        st.addWidget(self.side_state_lbl, 1)
        card.body.addLayout(st)
        lay.addWidget(card, 3)

        act = Card("ATIVIDADE RECENTE", "▦")
        self.activity_list = QListWidget()
        self.activity_list.setSelectionMode(QAbstractItemView.NoSelection)
        self.activity_list.setStyleSheet("border: none;")
        act.body.addWidget(self.activity_list)
        lay.addWidget(act, 1)
        return wrap

    # ================================================================ rodapé

    def _build_statusbar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("statusbar")
        bar.setFixedHeight(34)
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(16, 0, 16, 0)
        self.sb_project = _label("Projeto: —")
        self.sb_safe = _label("")
        self.sb_ai = _label("")
        self.sb_mode = _label("")
        self.sb_cost = _label("")
        self.sb_clock = _label("")
        for w in (self.sb_project, self.sb_safe, self.sb_ai, self.sb_mode, self.sb_cost, self.sb_clock):
            lay.addWidget(w)
            lay.addStretch()
        return bar

    # ================================================================ página Início

    def _page_home(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(12, 10, 4, 10)
        lay.setSpacing(10)
        banner = Banner()
        banner.import_clicked.connect(self.choose_zip)
        banner.open_clicked.connect(self.choose_project)
        lay.addWidget(banner, 5)

        cards = QHBoxLayout()
        cards.setSpacing(10)
        # Projeto atual
        c = Card("PROJETO ATUAL", "▣")
        self.home_project = _label("<b style='font-size:12pt'>📁 Nenhum projeto</b>")
        self.home_path = _label("Abra ou importe um projeto.", "muted", wrap=True)
        self.home_stack = _label("")
        self.home_status = _label("")
        for w in (self.home_project, self.home_path, self.home_stack, self.home_status):
            c.body.addWidget(w)
        c.body.addStretch()
        cards.addWidget(c, 3)
        # Conclusão
        c = Card("CONCLUSÃO", "◔")
        row = QHBoxLayout()
        self.ring = ScoreRing()
        row.addWidget(self.ring)
        col = QVBoxLayout()
        self.concl_rows = {n: StatusRow(n) for n in ("Estrutura", "Dependências", "Build", "Testes", "Segurança")}
        for r in self.concl_rows.values():
            col.addWidget(r)
        row.addLayout(col, 1)
        c.body.addLayout(row)
        cards.addWidget(c, 4)
        # Execução segura
        c = Card("EXECUÇÃO SEGURA", "⛨")
        self.safe_title = _label("")
        c.body.addWidget(self.safe_title)
        self.safe_rows = {n: StatusRow(n) for n in ("Restrito à pasta do projeto", "Desfazer por tarefa",
                                                     "Máscara de segredos", "Permissões")}
        for r in self.safe_rows.values():
            c.body.addWidget(r)
        c.body.addStretch()
        cards.addWidget(c, 4)
        # Gates
        c = Card("GATES", "✓")
        self.gates_score = _label("—", "big")
        c.body.addWidget(self.gates_score)
        self.gates_list = _label("Ainda não executados.", "muted", wrap=True)
        self.gates_list.setTextFormat(Qt.RichText)
        c.body.addWidget(self.gates_list)
        c.body.addStretch()
        run = QPushButton("▶ Executar")
        run.clicked.connect(self.run_gates)
        c.body.addWidget(run)
        cards.addWidget(c, 3)
        lay.addLayout(cards, 3)

        bottom = QHBoxLayout()
        bottom.setSpacing(10)
        c = Card("EXPLORADOR DE PROJETO", "🔍")
        refresh = QPushButton("⟳")
        refresh.setObjectName("icon")
        refresh.setToolTip("Abrir pasta no Explorer do Windows")
        refresh.clicked.connect(self.open_in_explorer)
        c.head.addWidget(refresh)
        self.tree = self._make_tree()
        c.body.addWidget(self.tree)
        bottom.addWidget(c, 2)

        c = Card()
        self.console_tabs = QTabWidget()
        self.console_tabs.addTab(self._tab_terminal(), "▸ TERMINAL")
        self.problems_list = QListWidget()
        self.problems_list.itemDoubleClicked.connect(self._open_problem)
        self.console_tabs.addTab(self.problems_list, "PROBLEMAS")
        self.gates_log = QPlainTextEdit()
        self.gates_log.setObjectName("console")
        self.gates_log.setReadOnly(True)
        self.console_tabs.addTab(self.gates_log, "GATES")
        self.diff_view = QTextBrowser()
        self.diff_view.setObjectName("console")
        self.console_tabs.addTab(self.diff_view, "DIFF")
        self.console_tabs.addTab(self._tab_build(), "BUILD")
        c.body.addWidget(self.console_tabs)
        bottom.addWidget(c, 5)
        lay.addLayout(bottom, 5)
        return page

    def _make_tree(self) -> QTreeView:
        tree = QTreeView()
        tree.setModel(self.fs_model)
        for col in (1, 2, 3):
            tree.hideColumn(col)
        tree.setHeaderHidden(True)
        tree.doubleClicked.connect(self._open_tree_item)
        return tree

    def _tab_terminal(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 4, 0, 0)
        self.terminal = QPlainTextEdit()
        self.terminal.setObjectName("console")
        self.terminal.setReadOnly(True)
        self.terminal.setMaximumBlockCount(5000)
        lay.addWidget(self.terminal)
        row = QHBoxLayout()
        row.addWidget(_label("$", "muted"))
        self.term_input = QLineEdit()
        self.term_input.setObjectName("console")
        self.term_input.setPlaceholderText("Comando na pasta do projeto (ex.: git status, python -m pytest)")
        self.term_input.returnPressed.connect(self.run_terminal_command)
        row.addWidget(self.term_input, 1)
        clear = QPushButton("Limpar")
        clear.clicked.connect(self.terminal.clear)
        row.addWidget(clear)
        lay.addLayout(row)
        return w

    def _tab_build(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        grid = QGridLayout()
        for i, (text, fn) in enumerate((("▶ Verificações (Gates)", self.run_gates),
                                        ("⟳ Atualizar build", lambda: self.go("atualizar")),
                                        ("⇩ Código em ZIP", self.export_project),
                                        ("⇩ App construído (ZIP)", self.download_app))):
            b = QPushButton(text)
            b.clicked.connect(fn)
            grid.addWidget(b, i // 2, i % 2)
        lay.addLayout(grid)
        self.build_view = QPlainTextEdit()
        self.build_view.setObjectName("console")
        self.build_view.setReadOnly(True)
        self.build_view.setPlaceholderText("Resultados de build e exportação aparecem aqui.")
        lay.addWidget(self.build_view)
        return w

    # ================================================================ outras páginas

    def _page_shell(self, title: str, subtitle: str = "") -> tuple[QWidget, QVBoxLayout]:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(18, 14, 8, 14)
        lay.setSpacing(10)
        lay.addWidget(_label(title, "pageTitle"))
        if subtitle:
            lay.addWidget(_label(subtitle, "muted", wrap=True))
        return page, lay

    def _page_project(self) -> QWidget:
        page, lay = self._page_shell("Projeto", "Abra uma pasta, importe um ZIP ou exporte o projeto atual.")
        row = QHBoxLayout()
        for text, fn, name in (("🗁  Abrir pasta", self.choose_project, "primary"),
                               ("📁  Importar ZIP", self.choose_zip, "outline"),
                               ("⇩  Exportar código (ZIP)", self.export_project, None),
                               ("⇩  Baixar app (ZIP)", self.download_app, None),
                               ("Abrir no Explorer", self.open_in_explorer, None)):
            b = QPushButton(text)
            if name:
                b.setObjectName(name)
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch()
        lay.addLayout(row)
        card = Card("DETALHES", "ℹ")
        self.project_details = _label("Nenhum projeto aberto.", wrap=True)
        self.project_details.setTextFormat(Qt.RichText)
        card.body.addWidget(self.project_details)
        lay.addWidget(card)
        card = Card("RECENTES", "↺")
        self.recent_list = QListWidget()
        self.recent_list.itemDoubleClicked.connect(lambda it: self.open_project(Path(it.text())))
        card.body.addWidget(self.recent_list)
        card.body.addWidget(_label(f"ZIPs importados vão para: {projects_dir()}", "muted", wrap=True))
        lay.addWidget(card, 1)
        return page

    def _page_conclusion(self) -> QWidget:
        page, lay = self._page_shell(
            "Conclusão do projeto",
            "Pontuação calculada só com verificações reais: estrutura, dependências, build, testes e "
            "segredos expostos. Itens pendentes não contam até serem executados.")
        row = QHBoxLayout()
        self.ring_big = ScoreRing()
        row.addWidget(self.ring_big, alignment=Qt.AlignTop)
        self.concl_table = QTableWidget(0, 3)
        self.concl_table.setHorizontalHeaderLabels(["Item", "Situação", "Como foi verificado"])
        self.concl_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.concl_table.verticalHeader().hide()
        self.concl_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        row.addWidget(self.concl_table, 1)
        lay.addLayout(row, 1)
        b = QPushButton("▶ Executar verificações agora")
        b.setObjectName("primary")
        b.clicked.connect(self.run_gates)
        lay.addWidget(b, alignment=Qt.AlignLeft)
        return page

    def _page_safety(self) -> QWidget:
        page, lay = self._page_shell("Execução segura", "O que protege o seu projeto enquanto o agente trabalha.")
        card = Card("PERMISSÕES DO AGENTE", "⛨")
        self.safety_mode = QComboBox()
        for key, text in APPROVAL_MODES.items():
            self.safety_mode.addItem(text, key)
        self.safety_mode.setCurrentIndex(self.safety_mode.findData(self.settings.approval_mode))
        self.safety_mode.currentIndexChanged.connect(
            lambda: self.mode_combo.setCurrentIndex(self.mode_combo.findData(self.safety_mode.currentData())))
        card.body.addWidget(self.safety_mode)
        self.redact_chk = QCheckBox("Mascarar senhas e chaves antes de enviar à nuvem")
        self.redact_chk.setChecked(self.settings.redact_secrets)
        self.redact_chk.toggled.connect(self._redact_changed)
        card.body.addWidget(self.redact_chk)
        lay.addWidget(card)
        card = Card("GARANTIAS", "✓")
        text = (
            "✔ O agente só lê e escreve dentro da pasta do projeto; caminhos com '..' ou absolutos são recusados.<br>"
            "✔ Antes de alterar um arquivo pela primeira vez, uma cópia é guardada em <code>.fabrica/historico</code>; "
            "cada tarefa pode ser desfeita inteira em <b>Alterações</b>.<br>"
            "✔ Comandos têm limite de 5 minutos, podem ser parados a qualquer momento e o processo inteiro é encerrado.<br>"
            "✔ A chave de API fica no Gerenciador de Credenciais do Windows e não é repassada aos comandos do projeto.<br>"
            "✔ Com modelo local, nada sai do seu computador.<br><br>"
            f"<span style='color:{theme.YELLOW}'>⚠ Limites honestos: os comandos rodam com as permissões do seu "
            "usuário do Windows e o acesso à internet não é bloqueado. Use o modo <b>Perguntar antes</b> em "
            "projetos desconhecidos.</span>"
        )
        lbl = _label(text, wrap=True)
        lbl.setTextFormat(Qt.RichText)
        card.body.addWidget(lbl)
        lay.addWidget(card)
        lay.addStretch()
        return page

    def _page_changes(self) -> QWidget:
        page, lay = self._page_shell("Alterações", "Cada tarefa do agente fica registrada. Selecione para ver o diff "
                                                   "e desfaça se não gostar do resultado.")
        split = QSplitter()
        self.changes_list = QListWidget()
        self.changes_list.currentItemChanged.connect(self._show_change)
        split.addWidget(self.changes_list)
        self.change_diff = QTextBrowser()
        self.change_diff.setObjectName("console")
        split.addWidget(self.change_diff)
        split.setSizes([320, 700])
        lay.addWidget(split, 1)
        undo = QPushButton("↶ Desfazer esta tarefa")
        undo.setObjectName("danger")
        undo.clicked.connect(self._undo_selected)
        lay.addWidget(undo, alignment=Qt.AlignLeft)
        return page

    def _page_editor(self) -> QWidget:
        page, lay = self._page_shell("Editor de código", "Duplo clique abre o arquivo. Ctrl+S salva.")
        split = QSplitter()
        self.editor_tree = self._make_tree()
        split.addWidget(self.editor_tree)
        self.editor = EditorTabs()
        self.editor.saved.connect(lambda p: self.add_activity("ok", f"Arquivo salvo: {Path(p).name}"))
        split.addWidget(self.editor)
        split.setSizes([260, 900])
        lay.addWidget(split, 1)
        row = QHBoxLayout()
        save = QPushButton("💾 Salvar")
        save.clicked.connect(self.editor.save_current)
        ask = QPushButton("✦ Pedir ao agente para revisar este arquivo")
        ask.clicked.connect(lambda: self.quick_action("Explicar código"))
        row.addWidget(save)
        row.addWidget(ask)
        row.addStretch()
        lay.addLayout(row)
        return page

    def _page_gates(self) -> QWidget:
        page, lay = self._page_shell(
            "Gates e testes",
            "Verificações escolhidas pelo app conforme o tipo de projeto (nunca pela IA). "
            "O resultado é o código de saída real de cada comando.")
        row = QHBoxLayout()
        self.gates_run_btn = QPushButton("▶ Executar")
        self.gates_run_btn.setObjectName("primary")
        self.gates_run_btn.clicked.connect(self.run_gates)
        self.gates_cancel_btn = QPushButton("■ Cancelar")
        self.gates_cancel_btn.setEnabled(False)
        self.gates_cancel_btn.clicked.connect(self.cancel_gates)
        row.addWidget(self.gates_run_btn)
        row.addWidget(self.gates_cancel_btn)
        row.addStretch()
        lay.addLayout(row)
        split = QSplitter(Qt.Vertical)
        self.gates_table = QTableWidget(0, 4)
        self.gates_table.setHorizontalHeaderLabels(["Verificação", "Status", "Tempo", "Comando"])
        self.gates_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        self.gates_table.verticalHeader().hide()
        self.gates_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.gates_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.gates_table.currentCellChanged.connect(self._show_gate_output)
        split.addWidget(self.gates_table)
        self.gate_output = QPlainTextEdit()
        self.gate_output.setObjectName("console")
        self.gate_output.setReadOnly(True)
        split.addWidget(self.gate_output)
        lay.addWidget(split, 1)
        return page

    def _page_system(self) -> QWidget:
        page, lay = self._page_shell("Sistema", "Diagnóstico do computador e das ferramentas que o agente pode usar.")
        self.system_view = QTextBrowser()
        lay.addWidget(self.system_view, 1)
        b = QPushButton("⟳ Atualizar diagnóstico")
        b.clicked.connect(self._refresh_system)
        lay.addWidget(b, alignment=Qt.AlignLeft)
        return page

    # ================================================================ projeto

    def choose_project(self):
        folder = QFileDialog.getExistingDirectory(self, "Escolha a pasta do projeto",
                                                  self.settings.last_project or str(Path.home()))
        if folder:
            self.open_project(Path(folder))

    def choose_zip(self):
        path, _ = QFileDialog.getOpenFileName(self, "Importar projeto em ZIP", str(Path.home()), "Arquivos ZIP (*.zip)")
        if not path:
            return
        self.log(f"[ZIP] Importando {path}...")
        self.bg.start(lambda: import_zip(Path(path)), on_done=self._zip_imported,
                      on_error=lambda msg: self._fail("Importar ZIP", msg))

    def _zip_imported(self, dest: Path):
        self.log(f"[ZIP] Extraído com segurança em {dest}")
        self.add_activity("ok", f"ZIP importado: {dest.name}")
        self.open_project(dest)

    def open_project(self, path: Path):
        if self.thread is not None or self.gates_job is not None:
            QMessageBox.information(self, "Projeto", "Aguarde o agente ou as verificações terminarem.")
            return
        path = Path(path).resolve()
        if not path.is_dir():
            QMessageBox.warning(self, "Projeto", f"Pasta não encontrada:\n{path}")
            return
        if self.project and self.project != path:
            self.save_project_state(quiet=True)
        self.project = path
        self.agent = None
        self.gate_results = {}
        self.problems = []
        self.pending_items = []
        self.deps_found = []
        self.security_findings = []
        self._load_project_state(path)
        self.fs_model.setRootPath(str(path))
        self.fs_model.setNameFilters(["*"])
        for tree in (self.tree, self.editor_tree):
            tree.setRootIndex(self.fs_model.index(str(path)))
        self.settings.remember_project(str(path))
        self.store.save(self.settings)
        self.info = None
        self.home_project.setText(f"<b style='font-size:12pt'>📁 {html.escape(path.name)}</b>")
        self.home_path.setText(str(path))
        self.home_stack.setText("Analisando o projeto…")
        self.log(f"[OK] Projeto aberto: {path}")
        self.add_activity("ok", f"Projeto aberto: {path.name}")
        self.gates_log.clear()
        self.diff_view.clear()
        self._refresh_all()
        self._inspect_async(path)
        self.refresh_git()
        self.refresh_mockups()
        # Busca de segredos é rápida e já alimenta o item Segurança.
        self.bg.start(lambda: checks_mod.run_check(checks_mod.Check("Segredos no código", None), path, None),
                      on_done=self._gate_result)

    def _inspect_async(self, path: Path):
        def done(info):
            if self.project == path:  # o usuário pode ter trocado de projeto enquanto isso
                self.info = info
                self.log(f"[INFO] Tipo detectado: {info.stack}")
                self._refresh_all()

        self.bg.start(lambda: inspect_project(path), on_done=done,
                      on_error=lambda m: self.log(f"[ERRO] Não consegui analisar a pasta: {m}"))

    def export_project(self):
        if not self.project:
            QMessageBox.information(self, "Exportar", "Abra um projeto primeiro.")
            return
        default = str(Path.home() / f"{self.project.name}-{time.strftime('%Y%m%d-%H%M')}.zip")
        dest, _ = QFileDialog.getSaveFileName(self, "Exportar projeto", default, "Arquivos ZIP (*.zip)")
        if not dest:
            return
        self.bg.start(lambda: export_zip(self.project, Path(dest)), on_done=self._exported,
                      on_error=lambda m: self._fail("Exportar", m))

    def _exported(self, result):
        path, count = result
        self.build_view.appendPlainText(f"ZIP exportado: {path} ({count} arquivos, sem .git/.fabrica/venv/node_modules)")
        self.log(f"[BUILD] ZIP exportado: {path}")
        self.add_activity("ok", f"Projeto exportado ({count} arquivos)")
        self.console_tabs.setCurrentIndex(4)

    def _open_tree_item(self, index):
        path = Path(self.fs_model.filePath(index))
        if path.is_file():
            self.open_in_editor(path)

    def open_in_editor(self, path: Path, line: int | None = None):
        if self.editor.open_file(path, line):
            self.go("editor")

    def _open_problem(self, item):
        prob = item.data(Qt.UserRole)
        if prob and self.project:
            self.open_in_editor(self.project / prob.path, prob.line)

    def open_in_explorer(self):
        if self.project:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.project)))

    # ================================================================ terminal

    def log(self, text: str):
        self.terminal.appendPlainText(text)

    def run_terminal_command(self):
        cmd = self.term_input.text().strip()
        if not cmd:
            return
        if not self.project:
            self.log("[ERRO] Abra um projeto primeiro.")
            return
        self.term_input.clear()
        self.term_input.setEnabled(False)
        self.log(f"({self.project.name}) $ {cmd}")
        box = ToolBox(self.project)
        self.bg.start(lambda: box.run_command(cmd), on_done=self._terminal_done,
                      on_error=lambda m: (self.log(f"[ERRO] {m}"), self.term_input.setEnabled(True)))

    def _terminal_done(self, output: str):
        self.log(output)
        self._collect_problems(output, "terminal")
        self.term_input.setEnabled(True)
        self.term_input.setFocus()

    # ================================================================ gates

    def run_gates(self):
        if not self.project:
            QMessageBox.information(self, "Gates", "Abra um projeto primeiro.")
            return
        if self.gates_job is not None:
            return
        if self.thread is not None:
            QMessageBox.information(self, "Gates", "Aguarde o agente terminar.")
            return
        root = self.project
        plan = checks_mod.plan_checks(root)
        self.gates_toolbox = ToolBox(root)
        box = self.gates_toolbox
        self.gate_results = {}
        self.problems = [p for p in self.problems if p.source not in {c.name for c in plan}]
        self.gates_run_btn.setEnabled(False)
        self.gates_cancel_btn.setEnabled(True)
        self.gates_log.setPlainText("Executando verificações...\n")
        self.log(f"[GATES] {len(plan)} verificação(ões): " + ", ".join(c.name for c in plan))
        self._refresh_gates()

        def work(progress):
            for check in plan:
                progress(("start", check.name))
                progress(("result", checks_mod.run_check(check, root, box)))
            return True

        self.gates_job = self.bg.start(work, on_done=self._gates_done, on_error=self._gates_error,
                                       on_progress=self._gates_progress)

    def _gates_progress(self, event):
        kind, data = event
        if kind == "start":
            self.log(f"[GATES] Executando: {data}")
            self.gates_log.appendPlainText(f"… {data}")
        else:
            self._gate_result(data)

    def _gate_result(self, r: checks_mod.CheckResult):
        self.gate_results[r.name] = r
        if r.command:
            self.log(f"[GATE:{r.status}] {r.name} ({r.duration_s}s)")
            self.gates_log.appendPlainText(f"{r.status:5} {r.name} ({r.duration_s}s)")
        if self.project and r.status == "FAIL":
            self._collect_problems(r.output, r.name)
        self._refresh_gates()
        self._refresh_conclusion()

    def _gates_done(self, _):
        self._gates_finish()
        passed = sum(r.status == "PASS" for r in self.gate_results.values())
        total = sum(r.status != "SKIP" for r in self.gate_results.values())
        status = "ok" if passed == total else "fail"
        self.add_activity(status, f"Gates: {passed}/{total} PASS")
        self.log(f"[GATES] Concluído: {passed}/{total} PASS")

    def _gates_error(self, msg: str):
        self._gates_finish()
        self.log(f"[GATES] Interrompido: {msg or 'cancelado'}")
        self.add_activity("warn", "Gates cancelados")

    def _gates_finish(self):
        self.gates_job = None
        self.gates_toolbox = None
        self.gates_run_btn.setEnabled(True)
        self.gates_cancel_btn.setEnabled(False)

    def cancel_gates(self):
        if self.gates_toolbox is not None:
            self.gates_toolbox.cancel()

    def _show_gate_output(self, row, *_):
        item = self.gates_table.item(row, 0)
        if item:
            r = self.gate_results.get(item.text())
            self.gate_output.setPlainText(r.output if r else "")

    def _collect_problems(self, output: str, source: str):
        if not self.project:
            return
        new = checks_mod.parse_problems(output, self.project, source)
        known = {(p.path, p.line) for p in self.problems}
        self.problems += [p for p in new if (p.path, p.line) not in known]
        self._refresh_problems()

    def _refresh_problems(self):
        self.problems_list.clear()
        for p in self.problems:
            item = QListWidgetItem(f"✖  {p.path}:{p.line}  —  {p.message}")
            item.setData(Qt.UserRole, p)
            item.setToolTip(f"Origem: {p.source}. Duplo clique abre no editor.")
            self.problems_list.addItem(item)
        n = len(self.problems)
        self.console_tabs.setTabText(1, f"PROBLEMAS ({n})" if n else "PROBLEMAS")

    def _refresh_gates(self):
        results = [r for r in self.gate_results.values() if r.command or r.name == "Segredos no código"]
        counted = [r for r in results if r.status != "SKIP"]
        passed = sum(r.status == "PASS" for r in counted)
        self.gates_score.setText(f"{passed} / {len(counted)} PASS" if counted else "—")
        self.gates_score.setStyleSheet(f"color: {theme.GREEN if counted and passed == len(counted) else theme.TEXT};")
        lines = []
        for r in results[:6]:
            color = theme.STATUS_COLORS.get(r.status, theme.MUTED)
            lines.append(f"<tr><td><span style='color:{color}'>●</span> {html.escape(r.name)}</td>"
                         f"<td align='right' style='padding-left:8px;color:{color}'><b>{r.status}</b></td></tr>")
        self.gates_list.setText(f"<table width='100%'>{''.join(lines)}</table>" if lines else "Ainda não executados.")
        self.gates_table.setRowCount(len(results))
        for i, r in enumerate(results):
            for col, value in enumerate((r.name, r.status, f"{r.duration_s}s", r.command or "(interno)")):
                cell = QTableWidgetItem(value)
                if col == 1:
                    cell.setForeground(QColor(theme.STATUS_COLORS.get(r.status, theme.MUTED)))
                self.gates_table.setItem(i, col, cell)

    # ================================================================ conclusão

    def _conclusion_items(self) -> list[tuple[str, str, str]]:
        info = self.info
        if info is None:
            return []
        res = self.gate_results
        items = []
        items.append(("Estrutura", "PASS" if (info.manifests or info.has_readme) else "ATENÇÃO",
                      "README ou manifesto encontrado" if (info.manifests or info.has_readme)
                      else "Sem README nem manifesto (package.json, requirements.txt...)"))
        dep = next((r for n, r in res.items() if n.startswith("Dependências")), None)
        if dep:
            items.append(("Dependências", dep.status, dep.command or ""))
        else:
            items.append(("Dependências", "PASS" if info.manifests else "ATENÇÃO",
                          ", ".join(info.manifests) or "Nenhum manifesto de dependências"))
        for label, prefixes in (("Build", ("Compilação", "Build", "Lint")), ("Testes", ("Testes",))):
            rs = [r for n, r in res.items() if n.startswith(prefixes) and r.status != "SKIP"]
            if rs:
                status = "FAIL" if any(r.status == "FAIL" for r in rs) else "PASS"
                items.append((label, status, "; ".join(r.command for r in rs if r.command)))
            elif label == "Testes" and not info.has_tests:
                items.append((label, "ATENÇÃO", "O projeto não tem testes automatizados"))
            else:
                items.append((label, "PENDENTE", "Execute os Gates para verificar"))
        sec = res.get("Segredos no código")
        items.append(("Segurança", sec.status if sec else "PENDENTE",
                      "Busca de senhas e chaves nos arquivos" if sec else "Verificando..."))
        return items

    def _refresh_conclusion(self):
        items = self._conclusion_items()
        counted = [s for _, s, _ in items if s in ("PASS", "FAIL", "ATENÇÃO")]
        score = round(100 * sum(s == "PASS" for s in counted) / len(counted)) if counted else None
        self.ring.set_score(score)
        self.ring_big.set_score(score)
        labels = {"PENDENTE": "Pendente", "ATENÇÃO": "Atenção"}
        for name, row in self.concl_rows.items():
            found = next(((s, d) for n, s, d in items if n == name), ("PENDENTE", ""))
            row.set_status(found[0], labels.get(found[0]))
        self.concl_table.setRowCount(len(items))
        for i, (name, status, how) in enumerate(items):
            for col, value in enumerate((name, labels.get(status, status), how)):
                cell = QTableWidgetItem(value)
                if col == 1:
                    cell.setForeground(QColor(theme.STATUS_COLORS.get(status, theme.MUTED)))
                self.concl_table.setItem(i, col, cell)

    # ================================================================ alterações

    def _reload_changes(self):
        self.changes_list.clear()
        if not self.project:
            self.change_diff.setPlainText("Abra um projeto.")
            return
        for e in History(self.project).entries():
            status = "  [desfeita]" if e.rolled_back else ""
            item = QListWidgetItem(f"{e.id}{status}\n{e.summary[:70]}\n{len(e.files)} arquivo(s)")
            item.setData(Qt.UserRole, e)
            self.changes_list.addItem(item)
        if self.changes_list.count():
            self.changes_list.setCurrentRow(0)
        else:
            self.change_diff.setPlainText("Nenhuma alteração do agente neste projeto ainda.")

    def _show_change(self, item, _prev=None):
        entry = item.data(Qt.UserRole) if item else None
        if entry and self.project:
            try:
                self.change_diff.setHtml(diff_html(History(self.project).diff(entry.id)))
            except HistoryError as e:
                self.change_diff.setPlainText(str(e))

    def _undo_selected(self):
        item = self.changes_list.currentItem()
        entry = item.data(Qt.UserRole) if item else None
        if entry is None or not self.project:
            return
        if self.thread is not None:
            QMessageBox.information(self, "Desfazer", "Pare o agente antes de desfazer.")
            return
        newer = [e for e in History(self.project).entries() if e.id > entry.id and not e.rolled_back]
        warn = "\n\nAtenção: há tarefas mais novas; desfaça-as primeiro para não misturar versões." if newer else ""
        if QMessageBox.question(self, "Desfazer", f"Desfazer a tarefa {entry.id}?{warn}") != QMessageBox.Yes:
            return
        try:
            restored = History(self.project).rollback(entry.id)
        except HistoryError as e:
            QMessageBox.warning(self, "Desfazer", str(e))
            return
        self.add_activity("warn", f"Tarefa desfeita ({len(restored)} arquivo(s))")
        self.log(f"[DESFAZER] {entry.id}: {', '.join(restored)}")
        self._system("Alteração desfeita. Comece uma Nova conversa para o agente partir do estado atual.")
        self.editor.reload_from_disk()
        self._reload_changes()

    # ================================================================ sistema

    def _refresh_system(self):
        self.system_view.setHtml("<p>Coletando diagnóstico...</p>")
        s = self.settings

        def collect():
            from fabrica.providers import local_provider
            rows = [
                ("Aplicativo", f"{APP_NAME} {APP_VERSION}"),
                ("Windows", f"{platform.system()} {platform.release()} ({platform.version()})"),
                ("Processador", platform.processor() or platform.machine()),
                ("Pasta de dados", str(data_dir())),
                ("Python do sistema", checks_mod.python_command() or "não encontrado"),
            ]
            for tool in ("git", "node", "npm", "dotnet", "cargo", "go", "java"):
                rows.append((tool, shutil.which(tool) or "não encontrado"))
            active = {"local": "Modelo local", "cloud": f"{s.cloud_service} ({s.cloud_model})"}.get(
                s.provider, f"Claude ({s.anthropic_model})")
            rows.append(("IA em uso", active))
            key = "configurada ✓" if self.secrets.get(ANTHROPIC_KEY) else "não configurada"
            rows.append(("Chave do Claude", key))
            ckey = "configurada ✓" if self.secrets.get(cloud_key_name(s.cloud_service)) else "não configurada"
            rows.append((f"Chave do {s.cloud_service}", ckey))
            try:
                models = local_provider.list_models(s.local_base_url, timeout=2)
                rows.append(("Modelo local", f"online em {s.local_base_url} — {len(models)} modelo(s)"))
                for m in local_provider.ollama_loaded(s.local_base_url):
                    rows.append((f"Carregado: {m['name']}", local_provider.describe_load(m)))
            except Exception:
                rows.append(("Modelo local", f"offline em {s.local_base_url}"))
            gpu = sysinfo.gpu_percent()
            rows.append(("GPU NVIDIA", f"{gpu:.0f}% em uso" if gpu is not None else "não detectada"))
            return rows

        def show(rows):
            body = "".join(f"<tr><td style='color:{theme.MUTED};padding:4px 16px 4px 0'>{html.escape(k)}</td>"
                           f"<td>{html.escape(v)}</td></tr>" for k, v in rows)
            self.system_view.setHtml(f"<table>{body}</table>")

        self.bg.start(collect, on_done=show, on_error=lambda m: self.system_view.setPlainText(m))

    # ================================================================ configurações

    def open_settings(self):
        dlg = SettingsDialog(self.settings, self.secrets, self)
        if dlg.exec():
            self.store.save(self.settings)
            self.agent = None
            self.redact_chk.setChecked(self.settings.redact_secrets)
            self._refresh_all()
            self._slow_tick()
            self._system("Configurações salvas. A próxima mensagem começa uma conversa nova.")

    def open_help(self):
        QMessageBox.information(
            self, "Ajuda",
            "<b>Como usar</b><ol>"
            "<li><b>Config</b>: cole a chave do Claude ou escolha um modelo local (Ollama/LM Studio).</li>"
            "<li><b>Importar ZIP</b> ou <b>Abrir projeto</b>.</li>"
            "<li>Escreva a tarefa no Assistente e pressione Ctrl+Enter.</li></ol>"
            "<b>Modos</b>: Somente leitura (só analisa), Perguntar antes, Automático no projeto.<br>"
            "<b>Desfazer</b>: menu Alterações.<br>"
            "<b>Regras do projeto</b>: crie um AGENTS.md na pasta do projeto com instruções para o agente.")

    def _mode_changed(self):
        self.settings.approval_mode = self.mode_combo.currentData()
        self.store.save(self.settings)
        self.safety_mode.blockSignals(True)
        self.safety_mode.setCurrentIndex(self.safety_mode.findData(self.settings.approval_mode))
        self.safety_mode.blockSignals(False)
        if self.worker is not None:
            self.worker.auto_approve = self.settings.approval_mode == "auto"
        if self.agent is not None:
            self.agent.read_only = self.settings.approval_mode == "leitura"
        self._refresh_all()

    def _redact_changed(self, on: bool):
        self.settings.redact_secrets = on
        self.store.save(self.settings)
        if self.agent is not None:
            self.agent.redact = on and self.agent.provider.is_cloud
        self._refresh_all()

    # ================================================================ atualizações

    def _tick(self):
        cpu, used, total = sysinfo.cpu_ram()
        self.cpu_lbl.setText(f"<span style='color:{theme.MUTED}'>CPU</span><br><b>{cpu:.0f}%</b>")
        self.ram_lbl.setText(f"<span style='color:{theme.MUTED}'>RAM</span><br><b>{used:.1f}/{total:.0f} GB</b>")
        self.gpu_lbl.setVisible(self._gpu is not None)
        if self._gpu is not None:
            self.gpu_lbl.setText(f"<span style='color:{theme.ACCENT}'>GPU</span><br><b style='color:{theme.ACCENT}'>{self._gpu:.0f}%</b>")
        self.sb_clock.setText(time.strftime("%d/%m/%Y   %H:%M"))

    def _slow_tick(self):
        s = self.settings

        def probe():
            gpu = sysinfo.gpu_percent()
            note = ""
            if s.provider == "local":
                from fabrica.providers import local_provider
                try:
                    local_provider.list_models(s.local_base_url, timeout=2)
                    online = True
                    loaded = [m for m in local_provider.ollama_loaded(s.local_base_url)
                              if m["name"].split(":")[0] == s.local_model.split(":")[0]]
                    if loaded:
                        note = " Agora: " + local_provider.describe_load(loaded[0]) + "."
                except Exception:
                    online = False
            elif s.provider == "cloud":
                online = bool(self.secrets.get(cloud_key_name(s.cloud_service))) and bool(s.cloud_model)
            else:
                online = bool(self.secrets.get(ANTHROPIC_KEY))
            return gpu, online, note

        def apply(result):
            self._gpu, self._ai_online, self._ollama_note = result
            self._refresh_ai()
            self._tick()
            self._refresh_activity()

        self.bg.start(probe, on_done=apply)

    def _refresh_ai(self):
        s = self.settings
        online = self._ai_online
        if s.provider == "local":
            title = "IA LOCAL ATIVA" if online else "IA LOCAL OFFLINE"
            sub = f"{s.local_model}"
        elif s.provider == "cloud":
            name = s.cloud_service.upper()
            title = f"{name} ATIVO" if online else f"{name} SEM CHAVE"
            sub = s.cloud_model or "escolha o modelo"
        else:
            title = "CLAUDE ATIVO" if online else "CLAUDE SEM CHAVE"
            sub = s.anthropic_model
        color = theme.GREEN if online else theme.YELLOW
        self.ai_pill.setText(f"<span style='color:{color};font-size:14pt'>●</span>&nbsp; "
                             f"<b style='color:{color}'>{title}</b><br>"
                             f"<span style='color:{theme.MUTED}'>&nbsp;&nbsp;&nbsp;&nbsp;{html.escape(sub)}</span>")
        self.online_lbl.setText(f"<span style='color:{color}'>●</span> {'Online' if online else 'Offline'}")
        self.sb_ai.setText(f"<span style='color:{color}'>●</span> IA: {'Ativa' if online else 'Indisponível'}")

    def _refresh_all(self):
        s = self.settings
        mode = s.approval_mode
        mode_label = {"leitura": "Somente leitura", "manual": "Perguntar antes", "auto": "Automático"}[mode]
        self.safe_title.setText(f"<b style='color:{theme.GREEN};font-size:12pt'>✔ Operacional</b>")
        self.safe_rows["Restrito à pasta do projeto"].set_status("OK")
        self.safe_rows["Desfazer por tarefa"].set_status("ATIVO")
        self.safe_rows["Máscara de segredos"].set_status("ATIVO" if s.redact_secrets else "DESLIGADO")
        self.safe_rows["Permissões"].set_status("ATIVO" if mode != "auto" else "ATENÇÃO", mode_label)
        self.sb_safe.setText(f"<span style='color:{theme.GREEN}'>●</span> Execução segura: {mode_label}")
        model = {"local": s.local_model, "cloud": s.cloud_model}.get(s.provider, s.anthropic_model)
        self.sb_mode.setText(f"Modelo: {model}")
        spent = self.ledger.spent_today()
        limit = f" de US$ {s.daily_budget_usd:.2f}" if s.daily_budget_usd else ""
        self.sb_cost.setText(f"Gasto hoje: US$ {spent:.4f}{limit}")
        self._refresh_ai()
        info = self.info
        if info:
            self.home_project.setText(f"<b style='font-size:12pt'>📁 {html.escape(info.name)}</b>")
            self.home_path.setText(str(info.root))
            self.home_stack.setText(f"Tipo detectado: <b>{html.escape(info.stack)}</b>")
            busy = self.thread is not None
            self.home_status.setText(f"Status: <span style='color:{theme.YELLOW}'>"
                                     f"{'Agente trabalhando' if busy else 'Pronto'}</span>")
            self.sb_project.setText(f"Projeto: {info.name}")
            self.project_details.setText(
                f"<b>{html.escape(info.name)}</b><br>{html.escape(str(info.root))}<br><br>"
                f"Tipo: <b>{html.escape(info.stack)}</b><br>"
                f"Manifestos: {html.escape(', '.join(info.manifests) or 'nenhum')}<br>"
                f"Arquivos: {info.file_count}<br>"
                f"Testes: {'sim' if info.has_tests else 'não encontrados'} • README: {'sim' if info.has_readme else 'não'}"
                f" • Git: {'sim' if info.has_git else 'não'}<br>"
                f"Regras para o agente (AGENTS.md): {'sim' if (info.root / 'AGENTS.md').exists() else 'não'}")
        self.recent_list.clear()
        self.recent_list.addItems(s.recent_projects)
        self._refresh_conclusion()

    # ================================================================ atividade

    def add_activity(self, status: str, text: str):
        self.activity.insert(0, (time.time(), status, text))
        del self.activity[30:]
        self._refresh_activity()

    def _refresh_activity(self):
        icons = {"ok": ("✔", theme.GREEN), "fail": ("✖", theme.RED), "warn": ("●", theme.YELLOW)}
        self.activity_list.clear()
        now = time.time()
        for ts, status, text in self.activity:
            mins = int((now - ts) // 60)
            when = "agora" if mins < 1 else f"há {mins} min" if mins < 60 else f"há {mins // 60} h"
            icon, _ = icons.get(status, ("•", theme.MUTED))
            item = QListWidgetItem(f"{icon}  {text}   ·  {when}")
            item.setForeground(QColor(icons.get(status, ("", theme.TEXT))[1]))
            self.activity_list.addItem(item)
        if not self.activity:
            self.activity_list.addItem("Nenhuma atividade ainda.")

    # ================================================================ agente

    def _make_agent(self) -> Agent:
        from fabrica.providers.anthropic_provider import AnthropicProvider
        from fabrica.providers.local_provider import LocalProvider

        s = self.settings
        prompt = system_prompt(self.project)
        if s.provider == "local":
            provider = LocalProvider(s.local_base_url, s.local_model, prompt)
        elif s.provider == "cloud":
            key = self.secrets.get(cloud_key_name(s.cloud_service))
            if not key or not s.cloud_model:
                raise ProviderError(f"Configure a chave e o modelo do {s.cloud_service} em Configurações.")
            if any(c.isspace() for c in key):
                raise ProviderError(f"A chave do {s.cloud_service} salva é inválida (tem espaços ou quebras de "
                                    "linha). Em Configurações, clique em Remover e cole a chave correta.")
            provider = LocalProvider(s.cloud_base_url, s.cloud_model, prompt, api_key=key, label=s.cloud_service)
        else:
            provider = AnthropicProvider(self.secrets.get(ANTHROPIC_KEY) or "", s.anthropic_model, prompt)
        agent = Agent(provider, self.project, redact_secrets=s.redact_secrets,
                      ledger=self.ledger, daily_budget_usd=s.daily_budget_usd)
        agent.read_only = s.approval_mode == "leitura"
        return agent

    def quick_action(self, name: str):
        text = QUICK_ACTIONS[name]
        if name == "Explicar código":
            tab = self.editor.current()
            if tab is None or not self.project:
                QMessageBox.information(self, "Explicar código", "Abra um arquivo no Editor de Código primeiro.")
                return
            text = text.format(file=tab.path.relative_to(self.project).as_posix())
        if name == "Corrigir erros" and self.problems:
            listed = "\n".join(f"- {p.path}:{p.line}: {p.message}" for p in self.problems[:20])
            text += f"\n\nProblemas já detectados:\n{listed}"
        self.submit(text, read_only=name in READ_ONLY_ACTIONS)

    def send(self):
        text = self.prompt.toPlainText().strip()
        if text and self.submit(text):
            self.prompt.clear()

    def submit(self, text: str, read_only: bool = False, images: list[dict] | None = None) -> bool:
        """Manda um pedido ao agente. read_only=True: só analisa, não altera nada nesta tarefa."""
        if self.thread is not None:
            QMessageBox.information(self, "Agente", "O agente ainda está trabalhando. Aguarde, clique em Parar "
                                                    "ou coloque o pedido na fila (página Agente IA).")
            return False
        if not self.project:
            QMessageBox.information(self, "Agente", "Importe um ZIP ou abra a pasta do projeto primeiro.")
            return False
        shown = text
        if self.agent is None:
            try:
                self.agent = self._make_agent()
            except ProviderError as e:
                QMessageBox.warning(self, "Agente", str(e))
                self.open_settings()
                return False
            text = self._apply_resume(self.agent, text)
        self.agent.read_only = self.settings.approval_mode == "leitura" or read_only
        self._last_request = shown
        note = f"\n(📎 {len(images)} imagem(ns) anexada(s))" if images else ""
        if read_only:
            note += "\n(somente análise: nenhum arquivo será alterado)"
        self._user(shown + note)
        self._set_busy(True)
        self.add_activity("warn", "Agente trabalhando…")
        self.thread = QThread(self)
        self.worker = AgentWorker(self.agent, text, self.settings.approval_mode == "auto", images)
        self.worker.moveToThread(self.thread)
        self.thread.started.connect(self.worker.run)
        self.worker.text.connect(self._assistant_text)
        self.worker.tool.connect(self._tool)
        self.worker.tool_result.connect(self._tool_result)
        self.worker.notice.connect(self._system)
        self.worker.plan.connect(self._plan)
        self.worker.approval_needed.connect(self._approval)
        self.worker.finished.connect(self._finished)
        self.worker.finished.connect(self.thread.quit)
        self.thread.finished.connect(self._cleanup)
        self.thread.start()
        self._refresh_all()
        return True

    def stop(self):
        if self.worker is not None:
            self.stop_btn.setEnabled(False)
            self._system("Parando…")
            self.worker.stop()

    def new_conversation(self):
        if self.thread is not None:
            return
        self.agent = None
        self.chat.clear()
        self.plan_box.hide()
        self._plan_steps = []
        self._saved_messages = []
        self._resume_messages = None
        self._resume_context = None
        self._system("Nova conversa.")
        self.save_project_state(quiet=True)

    def _set_busy(self, busy: bool):
        self.send_btn.setEnabled(not busy)
        self.send_btn.setText("⏳" if busy else "➤")
        self.new_btn.setEnabled(not busy)
        self.stop_btn.setEnabled(busy)
        self.prompt.setReadOnly(busy)
        self.big_send.setEnabled(not busy)
        self.big_stop.setEnabled(busy)
        self.resume_btn.setEnabled(not busy)
        self.side_resume_btn.setEnabled(not busy)
        if busy:
            self._busy_since = time.monotonic()
            first_local = self.settings.provider == "local" and not self._local_loaded
            self._set_phase("Carregando o modelo local e pensando" if first_local else "Pensando")
            self.busy_timer.start(500)
            self.flush_timer.start()
        else:
            self._flush_text()
            self.busy_timer.stop()
            self.flush_timer.stop()
            self.busy_lbl.hide()

    def _set_phase(self, phase: str):
        self._phase = phase
        self._phase_since = time.monotonic()
        self._update_busy()

    def _update_busy(self):
        """Mostra que a IA está trabalhando (o modelo pode levar vários segundos para responder)."""
        now = time.monotonic()
        total = int(now - self._busy_since)
        waiting = int(now - self._phase_since)
        dots = "." * (1 + total % 3)
        text = f"⏳ {self._phase}{dots}  {waiting} s  (tarefa: {total // 60}:{total % 60:02d})"
        if waiting >= 40 and self._phase.startswith(("Pensando", "Carregando")):
            if self.settings.provider == "local":
                text += ("\nModelos locais grandes podem demorar, principalmente sem placa de vídeo. "
                         "Veja em Sistema se o modelo está na GPU ou na CPU." + self._ollama_note)
            else:
                text += "\nA IA está demorando para responder; aguarde ou clique em Parar."
        self.busy_lbl.setText(text)
        self.busy_lbl.show()

    def _approval(self, name: str, detail: str):
        self._flush_text()
        self._set_phase("Aguardando sua permissão")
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
        self._flush_text()
        self._assistant_open = False
        # remove o "Agente trabalhando…"
        self.activity = [a for a in self.activity if a[2] != "Agente trabalhando…"]
        if result.error:
            self._error(result.error)
            self.add_activity("fail", "Agente: erro — " + result.error[:60])
        elif result.stopped:
            self.add_activity("warn", "Agente interrompido")
        else:
            self.add_activity("ok", "Tarefa do agente concluída")
        if result.change_id and self.project:
            files = ", ".join(result.changed_files[:6]) + ("…" if len(result.changed_files) > 6 else "")
            self._system(f"{len(result.changed_files)} arquivo(s) alterado(s): {files}. "
                         "Veja a aba DIFF ou o menu Alterações para revisar ou desfazer.")
            self.add_activity("ok", f"Alteração aplicada ({len(result.changed_files)} arquivo(s))")
            try:
                self.diff_view.setHtml(diff_html(History(self.project).diff(result.change_id)))
                self.console_tabs.setCurrentIndex(3)
            except HistoryError:
                pass
            self.editor.reload_from_disk()
            self._inspect_async(self.project)
        tokens = result.input_tokens + result.output_tokens
        cost = f" • US$ {result.cost_usd:.4f}" if result.cost_usd else ""
        self._system(f"{result.steps} etapa(s) • {tokens:,} tokens{cost}".replace(",", "."))
        self._task_finished(result)
        if not result.error and not result.stopped:
            self.git_after_task(result)
        self.refresh_mockups()

    def _cleanup(self):
        self._set_busy(False)
        if self.worker is not None:
            self.worker.deleteLater()
        if self.thread is not None:
            self.thread.deleteLater()
        self.worker = None
        self.thread = None
        self._refresh_all()
        self.prompt.setFocus()
        self._after_cleanup()

    # --------------------------------------------------------------- transcrição

    def _append_html(self, fragment: str):
        self.chat.moveCursor(QTextCursor.End)
        self.chat.insertHtml(fragment)
        self.chat.moveCursor(QTextCursor.End)
        self.chat.ensureCursorVisible()

    def _user(self, text: str):
        self._assistant_open = False
        body = html.escape(text).replace("\n", "<br>")
        self._append_html(f'<br><div style="background:#0f2d44;padding:8px"><b>Você:</b> {body}</div><br>')

    def _assistant_text(self, delta: str):
        if not delta:
            return
        self._local_loaded = True
        if self._phase != "Escrevendo a resposta":
            self._set_phase("Escrevendo a resposta")
        # Junta os pedacinhos e desenha a cada 60 ms, em vez de redesenhar a cada palavra.
        self._pending_text += delta
        if not self.flush_timer.isActive():
            self._flush_text()

    def _flush_text(self):
        if not self._pending_text:
            return
        if not self._assistant_open:
            self._append_html(f'<br><b style="color:{theme.ACCENT}">Fábrica:</b> ')
            self._assistant_open = True
        self.chat.moveCursor(QTextCursor.End)
        self.chat.insertPlainText(self._pending_text)
        self._pending_text = ""
        self.chat.ensureCursorVisible()

    def _tool(self, name: str, detail: str):
        self._flush_text()
        self._local_loaded = True
        self._set_phase(f"{TOOL_LABELS.get(name, name)} {detail[:60]}")
        self._assistant_open = False
        label = TOOL_LABELS.get(name, name)
        self._append_html(f'<br><span style="color:#7fb3d5">⚙ {label}:</span> <code>{html.escape(detail[:200])}</code>')
        if name == "run_command":
            self.log(f"(agente) $ {detail}")

    def _tool_result(self, name: str, ok: bool, output: str):
        self._set_phase("Pensando no próximo passo")
        if name == "run_command":
            self.log(output)
            self._collect_problems(output, "agente")
            last = output.strip().splitlines()[-1] if output.strip() else ""
            color = theme.GREEN if last.endswith(": 0]") else theme.RED
            self._append_html(f'<br><span style="color:{color}">  {html.escape(last)}</span>')
        elif not ok:
            first = output.splitlines()[0] if output else "falhou"
            self._append_html(f'<br><span style="color:{theme.RED}">  ✖ {html.escape(first[:200])}</span>')

    def _plan(self, steps: list):
        self._plan_steps = list(steps)
        lines = ["<b>PLANO</b>"]
        for st in steps:
            icon, color = PLAN_ICONS.get(st.get("status"), PLAN_ICONS["pendente"])
            text = html.escape(str(st.get("text", "")))
            if st.get("status") == "concluido":
                text = f"<s>{text}</s>"
            lines.append(f"<span style='color:{color}'>{icon}</span> {text}")
        self.plan_box.setText("<br>".join(lines))
        self.plan_box.show()

    def _system(self, text: str):
        self._flush_text()
        self._assistant_open = False
        self._append_html(f'<br><i style="color:{theme.MUTED}">{html.escape(text)}</i>')

    def _error(self, text: str):
        self._flush_text()
        self._assistant_open = False
        self._append_html(f'<br><b style="color:{theme.RED}">Erro:</b> {html.escape(text)}')

    def _fail(self, title: str, msg: str):
        self.log(f"[ERRO] {title}: {msg}")
        self.add_activity("fail", f"{title}: falhou")
        QMessageBox.warning(self, title, msg)

    def closeEvent(self, event):
        if self.worker is not None:
            if QMessageBox.question(self, "Sair", "O agente ainda está trabalhando. Parar e sair?") != QMessageBox.Yes:
                event.ignore()
                return
            self.worker.stop()
            self.thread.quit()
            self.thread.wait(5000)
        self.cancel_gates()
        self.bg.wait_all(3000)
        self.save_project_state(quiet=True)
        event.accept()


def _scrollable(widget: QWidget, horizontal: bool = True) -> QScrollArea:
    """Em telas pequenas (1366x768) a página rola em vez de empurrar a janela para fora da tela."""
    area = QScrollArea()
    area.setObjectName("pageScroll")
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.NoFrame)
    if not horizontal:
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    area.setWidget(widget)
    return area


def diff_html(diff: str) -> str:
    out = []
    for line in diff.splitlines():
        esc = html.escape(line) or "&nbsp;"
        if line.startswith("+++") or line.startswith("---"):
            out.append(f"<b style='color:{theme.ACCENT}'>{esc}</b>")
        elif line.startswith("@@"):
            out.append(f"<span style='color:#b48ead'>{esc}</span>")
        elif line.startswith("+"):
            out.append(f"<span style='color:{theme.GREEN}'>{esc}</span>")
        elif line.startswith("-"):
            out.append(f"<span style='color:{theme.RED}'>{esc}</span>")
        else:
            out.append(f"<span style='color:{theme.MUTED}'>{esc}</span>")
    return ("<pre style='font-family:Consolas,monospace;font-size:9.5pt'>" + "<br>".join(out) + "</pre>")
