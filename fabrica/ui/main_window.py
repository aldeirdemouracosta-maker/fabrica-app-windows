"""Janela principal no layout do mockup aprovado: cabeçalho, menu lateral, páginas e assistente."""

from __future__ import annotations

import html
import re
import platform
import shutil
import time
from pathlib import Path

from PySide6.QtCore import QDir, Qt, QThread, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QIcon, QKeySequence, QPixmap, QShortcut, QTextCursor
from PySide6.QtWidgets import (
    QAbstractItemView, QButtonGroup, QCheckBox, QComboBox, QFileDialog, QFileSystemModel, QFrame,
    QGridLayout, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QMainWindow, QMenu, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton, QScrollArea, QSplitter,
    QStackedWidget,
    QTableWidget, QTableWidgetItem, QTabWidget, QTextBrowser, QTreeView, QVBoxLayout, QWidget,
)

from fabrica import APP_NAME, APP_VERSION
from fabrica.agent.agent import Agent, system_prompt
from fabrica.agent.history import History, HistoryError
from fabrica.agent.tools import ToolBox
from fabrica.core import checks as checks_mod
from fabrica.core.appstate import AppState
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
from fabrica.agent.mentions import expand_mentions
from fabrica.core.config import AUTO_COMPACT_AT, context_limit
from fabrica.ui.worker import AgentWorker

TOOL_LABELS = {
    "list_dir": "Listando", "read_file": "Lendo", "search": "Procurando", "glob": "Achando arquivos",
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
    "Refatorar": "Refatore {alvo} para ficar mais legível e fácil de manter, sem mudar o comportamento: nomes "
                 "claros, funções menores, sem duplicação. Rode os testes antes e depois e mostre o que mudou.",
}
# (rótulo, ícone, ação) dos botões "Ações da assistente" — mockup 2
ACTION_TILES = [("Analisar", "🔍", "Analisar projeto"), ("Corrigir", "🛠", "Corrigir erros"),
                ("Explicar", "💬", "Explicar código"), ("Interface", "🖼", "Gerar interface"),
                ("Testar", "▶", "testes"), ("Refatorar", "♻", "Refatorar"),
                ("Sugestões", "💡", "Sugestões"), ("Pendências", "☑", "pendencias")]
TILE_TIPS = {"Analisar": "Analisa o projeto, sem alterar nada", "Corrigir": "Roda os testes e corrige o que falhar",
             "Explicar": "Explica o arquivo aberto no editor", "Interface": "Cria ou melhora a interface",
             "Testar": "Roda os testes de verdade e mostra o resultado", "Refatorar": "Deixa o código mais limpo",
             "Sugestões": "Ajustes e novas construções sugeridos, sem alterar nada",
             "Pendências": "Tudo o que falta para o projeto ficar completo"}
READ_ONLY_ACTIONS = {"Analisar projeto", "Explicar código", "Sugestões"}
NAV_MAIN = [
    ("inicio", "⌂", "Início"), ("projeto", "▤", "Projeto"), ("agente", "✦", "IA"),
    ("studio", "✎", "Mockups e UI"), ("atualizar", "⟳", "Build"), ("gates", "✓", "Testes"),
    ("git", "⎇", "Git e GitHub"), ("pendencias", "☑", "Pendências"),
]
NAV_MORE = [  # grupo "Mais", recolhido por padrão para o menu ficar limpo
    ("conclusao", "◔", "Conclusão"), ("analise", "⛊", "Segurança"), ("seguranca", "⛨", "Execução Segura"),
    ("alteracoes", "↺", "Alterações"), ("editor", "⌨", "Editor"), ("sistema", "⚙", "Sistema"),
    ("config", "☰", "Configuração"),
]
NAV = NAV_MAIN + NAV_MORE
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
        self._context_used = 0           # tokens da conversa na última volta (resumo automático em 80%)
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
        self.appstate = AppState()
        self._chip_actions: list[tuple[str, object]] = []
        self._tests_from_chat = False
        self._last_score: int | None = None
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
        self.assistant_area = _scrollable(self._build_assistant(), horizontal=False)
        self.assistant_area.setFixedWidth(392)
        body.addWidget(self.assistant_area)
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
        self._apply_state()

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
        for entry in NAV_MAIN + [None] + NAV_MORE:
            if entry is None:
                self.more_btn = QPushButton("⋯   Mais  ▾")
                self.more_btn.setObjectName("nav")
                self.more_btn.clicked.connect(lambda: self._toggle_more())
                nav_lay.addWidget(self.more_btn)
                continue
            key, icon, text = entry
            b = QPushButton(f"{icon}   {text}")
            b.setObjectName("nav")
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, k=key: self.go(k))
            self.nav_group.addButton(b)
            self.nav_buttons[key] = b
            nav_lay.addWidget(b)
        nav_lay.addStretch()
        self._toggle_more(False)
        lay.addWidget(_scrollable(nav, horizontal=False), 1)
        card = Card()
        logo = QLabel()
        logo.setPixmap(QPixmap(str(theme.ASSETS / "logo.png")).scaled(38, 38, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        row = QHBoxLayout()
        row.addWidget(logo)
        row.addWidget(_label("<b>FÁBRICA</b><br><span style='color:#7fa6bb'>APP</span>"))
        row.addStretch()
        card.body.addLayout(row)
        self.side_ai_lbl = _label("", wrap=True)
        self.side_ai_lbl.setStyleSheet("font-size: 9pt;")
        card.body.addWidget(self.side_ai_lbl)
        card.body.addWidget(_label(f"v{APP_VERSION}", "muted"), alignment=Qt.AlignCenter)
        lay.addWidget(card)
        return side

    def _toggle_more(self, show: bool | None = None):
        keys = [k for k, _, _ in NAV_MORE]
        if show is None:
            show = not self.nav_buttons[keys[0]].isVisible()
        for k in keys:
            self.nav_buttons[k].setVisible(show)
        self.more_btn.setText(f"⋯   Mais  {'▴' if show else '▾'}")

    def go(self, key: str):
        if key in {k for k, _, _ in NAV_MORE} and not self.nav_buttons[key].isVisible():
            self._toggle_more(True)
        if key == "config":
            self.open_settings()
            self.nav_buttons[self._current_nav].setChecked(True)
            return
        self._current_nav = key
        self.nav_buttons[key].setChecked(True)
        self.pages.setCurrentIndex(self.page_index[key])
        # Na página IA a conversa já está em tela cheia: o painel lateral sai de cena, e a conversa
        # (um só documento nas duas telas) volta a quebrar as linhas na largura de quem está visível.
        self.assistant_area.setVisible(key != "agente")
        view = self.chat_big if key == "agente" else self.chat
        view.setLineWrapMode(QTextBrowser.NoWrap)       # trocar o modo força o Qt a refazer as linhas
        view.setLineWrapMode(QTextBrowser.WidgetWidth)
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
        lay.setSpacing(8)

        card = Card("ASSISTENTE IA", "✦")
        self.online_lbl = QLabel()
        card.head.addWidget(self.online_lbl)
        more = QPushButton("⋯")
        more.setObjectName("icon")
        more.setToolTip("Mais opções")
        menu = QMenu(more)
        menu.addAction("Nova conversa", self.new_conversation)
        menu.addAction("💾 Salvar estado do projeto", lambda: self.save_project_state())
        menu.addAction("▶ Retomar projeto", self.resume_project)
        menu.addSeparator()
        menu.addAction("Abrir conversa em tela cheia", lambda: self.go("agente"))
        more.setMenu(menu)
        card.head.addWidget(more)

        who = QHBoxLayout()
        avatar = QLabel()
        avatar.setPixmap(QPixmap(str(theme.ASSETS / "avatar.png")).scaled(58, 58, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        who.addWidget(avatar)
        col = QVBoxLayout()
        col.setSpacing(0)
        self.ada_name = QLabel()
        self.ada_name.setStyleSheet("font-size: 14pt; font-weight: 800;")
        self.ada_role = _label("Assistente de programação: analisa, corrige, testa e explica.", "muted", wrap=True)
        col.addWidget(self.ada_name)
        col.addWidget(self.ada_role)
        who.addLayout(col, 1)
        card.body.addLayout(who)

        self.plan_box = QLabel()
        self.plan_box.setWordWrap(True)
        self.plan_box.setTextFormat(Qt.RichText)
        self.plan_box.setStyleSheet(f"background: #081623; border: 1px solid {theme.BORDER}; border-radius: 8px; padding: 8px;")
        self.plan_box.hide()
        card.body.addWidget(self.plan_box)

        self.chat = QTextBrowser()
        self.chat.setOpenExternalLinks(True)
        self.chat.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.chat.setMinimumHeight(140)
        card.body.addWidget(self.chat, 1)
        self.busy_lbl = QLabel()
        self.busy_lbl.setWordWrap(True)
        self.busy_lbl.setStyleSheet(f"color: {theme.ACCENT}; background: transparent;")
        self.busy_lbl.hide()
        card.body.addWidget(self.busy_lbl)

        # Botões Sim/Não e próximos passos sugeridos pela Ada
        self.chips = QWidget()
        self.chips_lay = QVBoxLayout(self.chips)
        self.chips_lay.setContentsMargins(0, 0, 0, 0)
        self.chips_lay.setSpacing(4)
        self.chips.hide()
        card.body.addWidget(self.chips)

        self.prompt = QPlainTextEdit()
        self.prompt.setFixedHeight(58)
        QShortcut(QKeySequence("Ctrl+Return"), self.prompt, activated=self.send)
        in_row = QHBoxLayout()
        in_row.addWidget(self.prompt, 1)
        self.send_btn = QPushButton("➤")
        self.send_btn.setObjectName("send")
        self.send_btn.setToolTip("Enviar (Ctrl+Enter)")
        self.send_btn.setFixedSize(46, 58)
        self.send_btn.clicked.connect(self.send)
        in_row.addWidget(self.send_btn)
        card.body.addLayout(in_row)

        self.actions_title = _label("", "muted")
        self.side_state_lbl = _label("", "muted")
        row = QHBoxLayout()
        row.addWidget(self.actions_title)
        row.addStretch()
        row.addWidget(self.side_state_lbl)
        card.body.addLayout(row)
        grid = QGridLayout()
        grid.setSpacing(6)
        self.action_tiles = []
        for i, (label, icon, action) in enumerate(ACTION_TILES):
            b = QPushButton(f"{icon}\n{label}")
            b.setObjectName("tile")
            b.setToolTip(TILE_TIPS.get(label, ""))
            b.clicked.connect(lambda _=False, a=action: self._tile(a))
            grid.addWidget(b, i // 4, i % 4)
            self.action_tiles.append(b)
        card.body.addLayout(grid)

        row = QHBoxLayout()
        row.addWidget(_label("Modo:", "muted"))
        self.mode_combo = QComboBox()
        for key, text in APPROVAL_MODES.items():
            self.mode_combo.addItem(text.split(" — ")[0], key)
            self.mode_combo.setItemData(self.mode_combo.count() - 1, text, Qt.ToolTipRole)
        self.mode_combo.setCurrentIndex(self.mode_combo.findData(self.settings.approval_mode))
        self.mode_combo.currentIndexChanged.connect(self._mode_changed)
        row.addWidget(self.mode_combo, 1)
        self.stop_btn = QPushButton("■ Parar")
        self.stop_btn.setObjectName("danger")
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self.stop)
        row.addWidget(self.stop_btn)
        card.body.addLayout(row)
        st = QHBoxLayout()
        self.new_btn = QPushButton("Nova conversa")
        self.new_btn.clicked.connect(self.new_conversation)
        self.side_save_btn = QPushButton("💾")
        self.side_save_btn.setToolTip("Salvar estado: conversa, plano e fila de tarefas, para retomar depois")
        self.side_save_btn.clicked.connect(lambda: self.save_project_state())
        self.side_resume_btn = QPushButton("▶ Retomar")
        self.side_resume_btn.setToolTip("Continua o trabalho salvo: fila pendente ou conversa anterior")
        self.side_resume_btn.clicked.connect(self.resume_project)
        st.addWidget(self.new_btn, 1)
        st.addWidget(self.side_save_btn)
        st.addWidget(self.side_resume_btn, 1)
        card.body.addLayout(st)
        lay.addWidget(card, 1)
        self._apply_assistant_name()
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
        self.home_views = QStackedWidget()
        lay.addWidget(self.home_views)

        # --- sem projeto: só as boas-vindas e como começar
        hero = QWidget()
        hl = QVBoxLayout(hero)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(10)
        banner = Banner()
        banner.import_clicked.connect(self.choose_zip)
        banner.open_clicked.connect(self.choose_project)
        banner.new_clicked.connect(self.new_project)
        hl.addWidget(banner, 3)
        row = QHBoxLayout()
        row.setSpacing(10)
        c = Card("PROJETOS RECENTES", "↺")
        self.home_recent = QListWidget()
        self.home_recent.itemActivated.connect(lambda it: self.open_project(Path(it.data(Qt.UserRole))))
        self.home_recent.itemDoubleClicked.connect(lambda it: self.open_project(Path(it.data(Qt.UserRole))))
        c.body.addWidget(self.home_recent)
        row.addWidget(c, 3)
        c = Card("COMO COMEÇAR", "✦")
        self.home_howto = _label("", wrap=True)
        self.home_howto.setTextFormat(Qt.RichText)
        c.body.addWidget(self.home_howto)
        c.body.addStretch()
        row.addWidget(c, 2)
        hl.addLayout(row, 2)
        self.home_views.addWidget(hero)

        # --- com projeto: explorador, diff/terminal e os cartões de situação
        work = QWidget()
        wl = QVBoxLayout(work)
        wl.setContentsMargins(0, 0, 0, 0)
        wl.setSpacing(10)
        top = QHBoxLayout()
        self.home_title = _label("", "pageTitle")
        self.home_badge = QLabel()
        self.home_info = _label("", "muted")
        top.addWidget(self.home_title)
        top.addSpacing(10)
        top.addWidget(self.home_badge)
        top.addSpacing(10)
        top.addWidget(self.home_info, 1)
        close = QPushButton("Fechar projeto")
        close.clicked.connect(self.close_project)
        top.addWidget(close)
        wl.addLayout(top)

        split = QSplitter(Qt.Horizontal)
        c = Card("EXPLORADOR DE PROJETO", "🔍")
        refresh = QPushButton("↗")
        refresh.setObjectName("icon")
        refresh.setToolTip("Abrir pasta no Explorer do Windows")
        refresh.clicked.connect(self.open_in_explorer)
        c.head.addWidget(refresh)
        self.tree = self._make_tree()
        c.body.addWidget(self.tree)
        split.addWidget(c)

        c = Card()
        self.console_tabs = QTabWidget()
        self.diff_view = QTextBrowser()
        self.diff_view.setObjectName("console")
        self.diff_view.setPlaceholderText("Quando a Ada alterar arquivos, o que mudou aparece aqui "
                                          "(vermelho = removido, verde = adicionado).")
        self.console_tabs.addTab(self.diff_view, "DIFF")
        self.console_tabs.addTab(self._tab_terminal(), "TERMINAL")
        self.problems_list = QListWidget()
        self.problems_list.itemDoubleClicked.connect(self._open_problem)
        self.console_tabs.addTab(self.problems_list, "PROBLEMAS")
        self.gates_log = QPlainTextEdit()
        self.gates_log.setObjectName("console")
        self.gates_log.setReadOnly(True)
        self.console_tabs.addTab(self.gates_log, "SAÍDA")
        self.build_tab = self._tab_build()
        self.console_tabs.addTab(self.build_tab, "BUILD")
        self.activity_list = QListWidget()
        self.activity_list.setSelectionMode(QAbstractItemView.NoSelection)
        self.console_tabs.addTab(self.activity_list, "ATIVIDADE")
        c.body.addWidget(self.console_tabs)
        split.addWidget(c)
        split.setStretchFactor(0, 2)
        split.setStretchFactor(1, 5)
        wl.addWidget(split, 1)

        cards = QHBoxLayout()
        cards.setSpacing(10)
        c = Card("CONCLUSÃO", "📈")
        self.concl_big = QLabel()
        self.concl_bar = QProgressBar()
        self.concl_bar.setRange(0, 100)
        self.concl_bar.setTextVisible(False)
        self.concl_bar.setFixedHeight(8)
        self.concl_note = _label("", "muted", wrap=True)
        more = QPushButton("Detalhes")
        more.clicked.connect(lambda: self.go("conclusao"))
        for w in (self.concl_big, self.concl_bar, self.concl_note):
            c.body.addWidget(w)
        c.body.addStretch()
        c.body.addWidget(more, alignment=Qt.AlignLeft)
        cards.addWidget(c, 1)

        c = Card("EXECUÇÃO SEGURA", "⛨")
        self.safe_big = QLabel()
        self.safe_sub = _label("", "muted", wrap=True)
        c.body.addWidget(self.safe_big)
        c.body.addWidget(self.safe_sub)
        c.body.addStretch()
        cards.addWidget(c, 1)

        c = Card("GATES", "✓")
        self.gates_big = QLabel()
        self.gates_dots = QLabel()
        self.gates_dots.setWordWrap(True)
        self.gates_dots.setTextFormat(Qt.RichText)
        c.body.addWidget(self.gates_big)
        c.body.addWidget(self.gates_dots)
        self.gates_fail = QFrame()
        self.gates_fail.setObjectName("failBox")
        fl = QVBoxLayout(self.gates_fail)
        fl.setContentsMargins(10, 6, 10, 6)
        self.gates_fail_lbl = QLabel()
        self.gates_fail_lbl.setWordWrap(True)
        self.gates_fail_lbl.setTextFormat(Qt.RichText)
        fix = QPushButton("🛠 Corrigir com a assistente")
        fix.clicked.connect(lambda: self.quick_action("Corrigir erros"))
        self.gates_fix_btn = fix
        fl.addWidget(self.gates_fail_lbl)
        fl.addWidget(fix, alignment=Qt.AlignLeft)
        self.gates_fail.hide()
        c.body.addWidget(self.gates_fail)
        c.body.addStretch()
        run = QPushButton("▶ Executar testes")
        run.clicked.connect(self.run_tests_from_chat)
        c.body.addWidget(run, alignment=Qt.AlignLeft)
        cards.addWidget(c, 1)
        wl.addLayout(cards)
        self.home_views.addWidget(work)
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
        self.appstate.open_project()
        self._chip_actions = []
        self._apply_state()
        self.home_title.setText(f"📁 {path.name}")
        self.home_info.setText("Analisando o projeto…")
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

    def close_project(self):
        if self.thread is not None or self.gates_job is not None:
            QMessageBox.information(self, "Projeto", "Aguarde a assistente ou os testes terminarem.")
            return
        self.save_project_state(quiet=True)
        self.project = None
        self.info = None
        self.agent = None
        self.gate_results = {}
        self.problems = []
        self.settings.last_project = ""
        self.store.save(self.settings)
        self.chat.clear()
        self.plan_box.hide()
        self.queue = []
        self._refresh_queue()
        self._state_loaded_for = None
        self.appstate.close_project()
        self._chip_actions = []
        self._apply_state()
        self._refresh_all()
        self.go("inicio")

    def new_project(self):
        name, ok = QInputDialog.getText(self, "Novo projeto", "Nome do projeto:")
        name = name.strip()
        if not ok or not name:
            return
        folder = re.sub(r'[<>:"/\\|?*]+', "-", name).strip(" .-") or "novo-projeto"
        dest = projects_dir() / folder
        if dest.exists():
            dest = dest.with_name(f"{folder}-{time.strftime('%Y%m%d-%H%M%S')}")
        desc, ok = QInputDialog.getMultiLineText(
            self, "Novo projeto", "O que o aplicativo deve fazer? (opcional)\n"
            "Se você descrever, a assistente cria a estrutura inicial.")
        try:
            dest.mkdir(parents=True)
            readme = f"# {name}\n\n{desc.strip()}\n" if ok and desc.strip() else f"# {name}\n"
            (dest / "README.md").write_text(readme, encoding="utf-8")
        except OSError as e:
            self._fail("Novo projeto", str(e))
            return
        self.add_activity("ok", f"Projeto criado: {dest.name}")
        self.open_project(dest)
        if ok and desc.strip():
            self.submit(f"Crie a estrutura inicial deste projeto novo: {desc.strip()}\n"
                        "Escolha uma tecnologia simples e adequada (diga qual e por quê), crie os arquivos "
                        "essenciais, um teste básico e um README com como rodar. Rode o teste no final.")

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
        self.console_tabs.setCurrentWidget(self.build_tab)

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
        if self._tests_from_chat:
            QTimer.singleShot(0, self._report_tests)
        passed = sum(r.status == "PASS" for r in self.gate_results.values())
        total = sum(r.status != "SKIP" for r in self.gate_results.values())
        status = "ok" if passed == total else "fail"
        self.add_activity(status, f"Gates: {passed}/{total} PASS")
        self.log(f"[GATES] Concluído: {passed}/{total} PASS")

    def _gates_error(self, msg: str):
        self._gates_finish()
        if self._tests_from_chat:
            self._tests_from_chat = False
            self._assistant_note("Os testes foram cancelados.")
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
        self.console_tabs.setTabText(self.console_tabs.indexOf(self.problems_list), f"PROBLEMAS ({n})" if n else "PROBLEMAS")

    def _refresh_gates(self):
        results = [r for r in self.gate_results.values() if r.command or r.name == "Segredos no código"]
        counted = [r for r in results if r.status != "SKIP"]
        passed = sum(r.status == "PASS" for r in counted)
        all_ok = bool(counted) and passed == len(counted)
        color = theme.GREEN if all_ok else theme.YELLOW if counted else theme.MUTED
        self.gates_big.setText(f"<span style='color:{color};font-size:20pt;font-weight:800'>"
                               + (f"{passed}/{len(counted)} PASS" if counted else "—") + "</span>")
        dots = " ".join(f"<span style='color:{theme.STATUS_COLORS.get(r.status, theme.MUTED)}' "
                        f"title='{html.escape(r.name)}'>●</span>" for r in results)
        self.gates_dots.setText(dots + (f" <span style='color:{theme.MUTED}'>{len(results)} verificação(ões)</span>"
                                        if results else f"<span style='color:{theme.MUTED}'>Ainda não executados."
                                                        "</span>"))
        failed = [r for r in results if r.status == "FAIL"]
        if failed:
            first = failed[0]
            n_prob = sum(p.source == first.name for p in self.problems)
            detail = f"{n_prob} problema(s) apontado(s)" if n_prob else "veja a aba SAÍDA"
            more = f" e mais {len(failed) - 1}" if len(failed) > 1 else ""
            self.gates_fail_lbl.setText(f"<b style='color:{theme.RED}'>✖ {html.escape(first.name)} FAIL</b>{more}"
                                        f"<br><span style='color:{theme.MUTED}'>{detail}</span>")
        self.gates_fail.setVisible(bool(failed))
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
        self.ring_big.set_score(score)
        labels = {"PENDENTE": "Pendente", "ATENÇÃO": "Atenção"}
        self.concl_big.setText(f"<span style='color:{theme.ACCENT};font-size:26pt;font-weight:800'>"
                               f"{score if score is not None else '—'}</span>"
                               f"<span style='color:{theme.MUTED};font-size:13pt'> /100</span>")
        self.concl_bar.setValue(score or 0)
        trend = ""
        if score is not None and self._last_score is not None and score != self._last_score:
            trend = " • ✓ Melhorando" if score > self._last_score else " • ▼ Piorou"
        if score is not None:
            self._last_score = score
        pend = [n for n, st, _ in items if st in ("PENDENTE", "ATENÇÃO", "FAIL")]
        self.concl_note.setText(("Falta: " + ", ".join(pend) if pend else "Tudo verificado") + trend
                                if items else "Abra um projeto.")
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
            self._apply_assistant_name()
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
            from fabrica.providers.local_provider import local_server_name
            server = local_server_name(s.local_base_url)
            title = "IA LOCAL ATIVA" if online else "IA LOCAL OFFLINE"
            side = "IA local ativa" if online else "IA local offline"
            sub = f"{server} • {s.local_model}"
        elif s.provider == "cloud":
            name = s.cloud_service.upper()
            title = f"{name} ATIVO" if online else f"{name} SEM CHAVE"
            side = f"{s.cloud_service} {'ativo' if online else 'sem chave'}"
            sub = s.cloud_model or "escolha o modelo"
        else:
            title = "CLAUDE ATIVO" if online else "CLAUDE SEM CHAVE"
            side = f"Claude {'ativo' if online else 'sem chave'}"
            sub = s.anthropic_model
        color = theme.GREEN if online else theme.YELLOW
        self.ai_pill.setText(f"<span style='color:{color};font-size:14pt'>●</span>&nbsp; "
                             f"<b style='color:{color}'>{title}</b><br>"
                             f"<span style='color:{theme.MUTED}'>&nbsp;&nbsp;&nbsp;&nbsp;{html.escape(sub)}</span>")
        self.online_lbl.setText(f"<span style='color:{color}'>●</span> {'Online' if online else 'Offline'}")
        self.sb_ai.setText(f"<span style='color:{color}'>●</span> IA: {'Ativa' if online else 'Indisponível'}")
        self.side_ai_lbl.setText(f"<span style='color:{color}'>●</span> {html.escape(side)}<br>"
                                 f"<span style='color:{theme.MUTED}'>{html.escape(sub)}</span>")

    def _refresh_all(self):
        s = self.settings
        mode = s.approval_mode
        mode_label = {"leitura": "Somente leitura", "manual": "Perguntar antes", "auto": "Automático"}[mode]
        safe_color = theme.GREEN if mode != "auto" else theme.YELLOW
        self.safe_big.setText(f"<span style='color:{safe_color};font-size:20pt;font-weight:800'>"
                              f"✔ {'ATIVA' if mode != 'auto' else 'AUTOMÁTICA'}</span>")
        self.safe_sub.setText(f"{mode_label} • só dentro da pasta do projeto • cada tarefa pode ser desfeita"
                              f" • senhas mascaradas: {'sim' if s.redact_secrets else 'não'}")
        self.sb_safe.setText(f"<span style='color:{theme.GREEN}'>●</span> Execução segura: {mode_label}")
        model = {"local": s.local_model, "cloud": s.cloud_model}.get(s.provider, s.anthropic_model)
        self.sb_mode.setText(f"Modelo: {model}")
        spent = self.ledger.spent_today()
        limit = f" de US$ {s.daily_budget_usd:.2f}" if s.daily_budget_usd else ""
        self.sb_cost.setText(f"Gasto hoje: US$ {spent:.4f}{limit}")
        self._refresh_ai()
        info = self.info
        if info:
            busy = self.thread is not None
            self.home_title.setText(f"📁 {info.name}")
            color = theme.ACCENT if busy else theme.GREEN
            self.home_badge.setText(f"<span style='color:{color}'>● {'Assistente trabalhando' if busy else 'Aberto'}"
                                    "</span>")
            self.home_info.setText(f"{info.stack} • {info.file_count} arquivos • {info.root}")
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
        self.home_recent.clear()
        for path in s.recent_projects:
            item = QListWidgetItem(f"📁  {Path(path).name}\n      {path}")
            item.setData(Qt.UserRole, path)
            self.home_recent.addItem(item)
        if not s.recent_projects:
            self.home_recent.addItem("Nenhum projeto ainda.")
        name = s.assistant_name or "Ada"
        self.home_howto.setText(
            "<p><b>1.</b> Importe um ZIP, abra uma pasta ou crie um projeto novo.</p>"
            f"<p><b>2.</b> Peça à {html.escape(name)} o que você quer — ela analisa, corrige, testa e explica.</p>"
            "<p><b>3.</b> Revise o que mudou (aba DIFF), rode os testes e gere o build.</p>"
            "<p style='color:#7fa6bb'>O trabalho fica salvo: ao reabrir, é só clicar em ▶ Retomar.</p>")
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
        from fabrica.agent.factory import make_provider

        s = self.settings
        prompt = system_prompt(self.project, s.assistant_name, confirm_first=s.approval_mode == "manual")
        provider = make_provider(s, self.secrets, prompt)
        agent = Agent(provider, self.project, redact_secrets=s.redact_secrets,
                      ledger=self.ledger, daily_budget_usd=s.daily_budget_usd)
        agent.read_only = s.approval_mode == "leitura"
        return agent

    def quick_action(self, name: str):
        text = QUICK_ACTIONS[name]
        if name == "Refatorar":
            tab = self.editor.current()
            alvo = (f"o arquivo {tab.path.relative_to(self.project).as_posix()}" if tab and self.project
                    else "a parte do projeto que mais precisa (diga qual escolheu e por quê)")
            text = text.format(alvo=alvo)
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

    def submit(self, text: str, read_only: bool = False, images: list[dict] | None = None,
               auto_approve: bool = False) -> bool:
        """Manda um pedido ao agente. read_only=True: só analisa, não altera nada nesta tarefa."""
        if self.thread is not None:
            QMessageBox.information(self, "Agente", "O agente ainda está trabalhando. Aguarde, clique em Parar "
                                                    "ou coloque o pedido na fila (página Agente IA).")
            return False
        if not self.project:
            QMessageBox.information(self, "Agente", "Importe um ZIP ou abra a pasta do projeto primeiro.")
            return False
        shown = text
        text, attached = expand_mentions(self.project, text)
        compact = (self.agent is not None and
                   self._context_used >= AUTO_COMPACT_AT * context_limit(self.settings))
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
        if attached:
            note += "\n(📎 anexado: " + ", ".join(attached) + ")"
        if read_only:
            note += "\n(somente análise: nenhum arquivo será alterado)"
        self._user(shown + note)
        self._set_busy(True)
        self.add_activity("warn", "Agente trabalhando…")
        self.thread = QThread(self)
        self.appstate.start()
        self._chip_actions = []
        self._apply_state()
        self.worker = AgentWorker(self.agent, text, self.settings.approval_mode == "auto" or auto_approve, images,
                                  compact_first=compact, plan=self._plan_steps)
        if compact:
            self._context_used = 0
        self.worker.moveToThread(self.thread)
        self.thread.started.connect(self.worker.run)
        self.worker.text.connect(self._assistant_text)
        self.worker.tool.connect(self._tool)
        self.worker.tool_result.connect(self._tool_result)
        self.worker.notice.connect(self._system)
        self.worker.plan.connect(self._plan)
        self.worker.approval_needed.connect(self._approval)
        self.worker.question_needed.connect(self._question)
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
        self._context_used = 0
        self.chat.clear()
        self.plan_box.hide()
        self._plan_steps = []
        self._saved_messages = []
        self._resume_messages = None
        self._resume_context = None
        self._system("Nova conversa.")
        self.save_project_state(quiet=True)

    # ------------------------------------------------------------ estado da tela

    def _apply_state(self):
        st = self.appstate
        if hasattr(self, "home_views"):
            self.home_views.setCurrentIndex(1 if st.show_workspace else 0)
        enabled = st.actions_enabled and self.project is not None and self.thread is None
        for b in getattr(self, "action_tiles", []):
            b.setEnabled(enabled)
        self._render_chips()

    def _render_chips(self):
        for box, lay in ((self.chips, self.chips_lay), (getattr(self, "chips_big", None), getattr(self, "chips_big_lay", None))):
            if box is not None:
                self._fill_chips(box, lay)
        for view in (self.chat, getattr(self, "chat_big", None)):
            if view is not None:
                bar = view.verticalScrollBar()
                QTimer.singleShot(0, lambda b=bar: b.setValue(b.maximum()))

    def _fill_chips(self, box: QWidget, lay: QVBoxLayout):
        while lay.count():
            w = lay.takeAt(0).widget()
            if w:
                w.hide()          # some na hora; senão fica desenhado embaixo dos novos até ser apagado
                w.setParent(None)
                w.deleteLater()
        busy = self.thread is not None
        shown = False
        if self.appstate.awaiting_confirmation and not busy:
            row = QWidget()
            rl = QHBoxLayout(row)
            rl.setContentsMargins(0, 0, 0, 0)
            yes = QPushButton("✔ Sim, continuar")
            yes.setObjectName("yes")
            yes.setToolTip("A assistente segue o plano; as ações desta tarefa ficam aprovadas.")
            yes.clicked.connect(self.confirm_yes)
            no = QPushButton("✖ Não")
            no.clicked.connect(self.confirm_no)
            rl.addWidget(yes, 1)
            rl.addWidget(no)
            lay.addWidget(row)
            shown = True
        if not busy:
            for label, fn in self._chip_actions[:3]:
                b = QPushButton(f"→  {label}")
                b.setObjectName("chip")
                b.setToolTip(label)
                b.clicked.connect(lambda _=False, f=fn: f())
                lay.addWidget(b)
                shown = True
        box.setVisible(shown)

    def confirm_yes(self):
        auto = self.settings.approval_mode != "leitura"
        self.submit("Sim, pode continuar.", auto_approve=auto)

    def confirm_no(self):
        self.appstate.cancel()
        self._chip_actions = []
        self._system("Ok, não vou continuar. Diga o que prefere fazer.")
        self._apply_state()

    def _tile(self, action: str):
        if action == "testes":
            self.run_tests_from_chat()
        elif action == "pendencias":
            self.go("pendencias")
        else:
            self.quick_action(action)

    def _apply_assistant_name(self):
        name = html.escape(self.settings.assistant_name or "Ada")
        self.ada_name.setText(name)
        self.prompt.setPlaceholderText(f"Pergunte algo à {self.settings.assistant_name or 'Ada'}…  (Ctrl+Enter envia)")
        self.actions_title.setText(f"Ações da {name}")

    def run_tests_from_chat(self):
        """Roda os testes de verdade (Gates) e a assistente conta o resultado na conversa."""
        if not self.project:
            QMessageBox.information(self, "Testes", "Abra um projeto primeiro.")
            return
        if self.gates_job is not None:
            return
        self._user("Executar os testes")
        self._tests_from_chat = True
        self._chip_actions = []
        self._apply_state()
        self.console_tabs.setCurrentWidget(self.gates_log)
        self.run_gates()
        if self.gates_job is None:
            self._tests_from_chat = False

    def _report_tests(self):
        self._tests_from_chat = False
        counted = [r for r in self.gate_results.values() if r.status != "SKIP"]
        passed = [r for r in counted if r.status == "PASS"]
        failed = [r for r in counted if r.status == "FAIL"]
        if not counted:
            self._assistant_note("Não foi possível executar os testes.\nMotivo: não encontrei verificações para "
                                 "este tipo de projeto.\n\nAlternativas:\n• Peça para eu criar testes\n"
                                 "• Abra Testes para ver o que é verificado")
            self._chip_actions = [("Criar testes automatizados para o projeto",
                                   lambda: self.submit("Crie testes automatizados para este projeto e rode-os."))]
        elif failed:
            names = ", ".join(r.name for r in failed[:3])
            self._assistant_note(f"Testes executados: {len(passed)}/{len(counted)} PASS.\n"
                                 f"Falharam: {names}. {len(self.problems)} problema(s) apontado(s).")
            self._chip_actions = [("Corrigir os erros automaticamente", lambda: self.quick_action("Corrigir erros")),
                                  ("Ver os detalhes das falhas", lambda: self.go("gates")),
                                  ("Rodar os testes de novo", self.run_tests_from_chat)]
        else:
            self._assistant_note(f"✓ Testes concluídos com sucesso: {len(passed)}/{len(counted)} PASS.")
            self._chip_actions = [("Gerar o build", lambda: self.go("atualizar")),
                                  ("Fazer commit desta versão", lambda: self.go("git")),
                                  ("Sugerir melhorias", lambda: self.quick_action("Sugestões"))]
        self._apply_state()

    def _assistant_note(self, text: str):
        """Mensagem da assistente que não passou pela IA (ex.: resultado real dos testes)."""
        self._flush_text()
        self._assistant_open = False
        self._append_html(self._speaker_html() + html.escape(text).replace("\n", "<br>") + "<br>")

    def _speaker_html(self) -> str:
        name = html.escape(self.settings.assistant_name or "Ada")
        return (f'<br><b style="color:{theme.ACCENT}">{name}</b> '
                f'<span style="color:{theme.MUTED};font-size:8pt">{time.strftime("%H:%M")}</span><br>')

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

    def _question(self, question: str, options: list):
        """A assistente pergunta algo no meio da tarefa."""
        self._flush_text()
        self._set_phase("Aguardando sua resposta")
        title = f"{self.settings.assistant_name or 'Ada'} pergunta"
        if options:
            answer, ok = QInputDialog.getItem(self, title, question, options, 0, True)
        else:
            answer, ok = QInputDialog.getText(self, title, question)
        answer = answer.strip() if ok else ""
        self._system(f"{question}\nSua resposta: {answer or '(sem resposta; a assistente decide)'}")
        if self.worker is not None:
            self.worker.answer_text(answer)

    def _finished(self, result):
        if result.last_input_tokens:
            self._context_used = result.last_input_tokens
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
                self.console_tabs.setCurrentWidget(self.diff_view)
            except HistoryError:
                pass
            self.editor.reload_from_disk()
            self._inspect_async(self.project)
        tokens = result.input_tokens + result.output_tokens
        cost = f" • US$ {result.cost_usd:.4f}" if result.cost_usd else ""
        self._system(f"{result.steps} etapa(s) • {tokens:,} tokens{cost}".replace(",", "."))
        self._task_finished(result)
        self.appstate.finish(not result.error and not result.stopped, result.final_text)
        self._chip_actions = [(step, lambda st=step: self.submit(st)) for step in self.appstate.next_steps]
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
        self._apply_state()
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
        self._append_html(
            '<br><table width="100%" cellspacing="0" cellpadding="8"><tr><td width="14%"></td>'
            f'<td bgcolor="#0f2d44">{body}<br><span style="color:{theme.MUTED};font-size:8pt">'
            f'Você · {time.strftime("%H:%M")}</span></td></tr></table>')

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
            self._append_html(self._speaker_html())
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
