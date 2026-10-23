"""Reference-based workspace, composed entirely of interactive native Qt widgets."""
from datetime import datetime
from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QAction, QKeySequence, QPixmap
from PySide6.QtWidgets import (
    QWidget, QFrame, QLabel, QVBoxLayout, QHBoxLayout, QGridLayout, QSplitter,
    QTabWidget, QPlainTextEdit, QTreeWidget, QTreeWidgetItem, QLineEdit,
    QMenu, QButtonGroup, QListWidget, QSizePolicy, QApplication,
)
from app.ui.desktop_components import HeroBanner, CompletionRing, button, icon, reference_asset, ASSETS
from app.editor.tabs import EditorTabs
from app.gates.problems_widget import ProblemsWidget
from app.sandbox.status import detect_capabilities
from app.core.app_info import APP_VERSION


def label(text, name=None, wrap=False):
    item = QLabel(text)
    if name:
        item.setObjectName(name)
    item.setWordWrap(wrap)
    return item


def panel(title, stock=None):
    frame = QFrame()
    frame.setObjectName("panel")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(12, 10, 12, 10)
    layout.setSpacing(6)
    header = QHBoxLayout()
    header.setSpacing(7)
    if stock:
        image = QLabel()
        image.setPixmap(icon(frame, stock).pixmap(14, 14))
        image.setFixedSize(16, 16)
        header.addWidget(image)
    header.addWidget(label(title, "panelTitle"))
    layout.addLayout(header)
    return frame, layout


def build_desktop(w):
    w.setAcceptDrops(True)
    w.setMinimumSize(1180, 720)
    root = QWidget()
    w.setCentralWidget(root)
    layout = QVBoxLayout(root)
    layout.setContentsMargins(6, 0, 6, 0)
    layout.setSpacing(7)
    layout.addWidget(topbar(w))
    body = QHBoxLayout()
    body.setSpacing(8)
    body.addWidget(sidebar(w))
    w.desktop_splitter = QSplitter(Qt.Horizontal)
    w.desktop_splitter.setChildrenCollapsible(False)
    w.desktop_splitter.addWidget(center(w))
    w.assistant_widget = assistant(w)
    w.desktop_splitter.addWidget(w.assistant_widget)
    w.desktop_splitter.setStretchFactor(0, 1)
    w.desktop_splitter.setStretchFactor(1, 0)
    w.desktop_splitter.setSizes([820, 275])
    body.addWidget(w.desktop_splitter, 1)
    layout.addLayout(body, 1)
    layout.addWidget(statusbar(w))
    setup_shortcuts(w)


def topbar(w):
    frame = QFrame()
    frame.setObjectName("topbar")
    frame.setFixedHeight(48)
    row = QHBoxLayout(frame)
    row.setContentsMargins(8, 3, 8, 3)
    row.setSpacing(12)
    logo = QLabel()
    logo.setPixmap(reference_asset((9, 5, 41, 37)).scaled(36, 34, Qt.KeepAspectRatio, Qt.SmoothTransformation))
    row.addWidget(logo)
    branding = QVBoxLayout()
    branding.setSpacing(0)
    branding.addWidget(label("FÁBRICA - APP", "brand"))
    branding.addWidget(label("LOCAL AI SOFTWARE ENGINEERING", "brandCaption"))
    row.addLayout(branding)
    w.tagline = label("IDEIAS EM APLICATIVOS REAIS\nCOM IA LOCAL", "muted")
    row.addWidget(w.tagline)
    row.addStretch()
    ai = QVBoxLayout()
    ai.setSpacing(0)
    w.ai_state = label("IA CONFIGURADA", "ok")
    w.ai_profile_lbl = label("Perfil", "muted")
    w.ai_profile_lbl.setMaximumWidth(170)
    ai.addWidget(w.ai_state)
    ai.addWidget(w.ai_profile_lbl)
    row.addLayout(ai)
    w.cpu_lbl = label("CPU —", "muted")
    w.ram_lbl = label("RAM —", "muted")
    for item in (w.cpu_lbl, w.ram_lbl):
        row.addWidget(item)
    row.addWidget(button("Tema", w.toggle_theme, stock="SP_DialogResetButton", name="topAction"))
    w.config_button = button("Config", lambda: w.config_menu.popup(
        w.config_button.mapToGlobal(w.config_button.rect().bottomLeft())),
        stock="settings", name="topAction")
    w.config_menu = config_menu(w)
    row.addWidget(w.config_button)
    row.addWidget(button("Ajuda", w.open_help, stock="SP_DialogHelpButton", name="topAction"))
    return frame


def add_action(menu, text, callback, shortcut=None, checkable=False, checked=False):
    action = QAction(text, menu)
    action.setCheckable(checkable)
    action.setChecked(checked)
    if shortcut:
        action.setShortcut(QKeySequence(shortcut))
    action.triggered.connect(callback)
    menu.addAction(action)
    return action


def config_menu(w):
    menu = QMenu(w)
    for text, callback in [
        ("IA / APIs", w.open_ai_settings), ("Modelos por tarefa", w.open_task_routing),
        ("Políticas e orçamento de IA", w.open_ai_policies),
        ("Privacidade", w.open_privacy_mode), ("Privacidade do projeto", w.open_project_privacy),
        ("Auditoria de IA", w.open_ai_audit),
        ("Terminal / agentes com login", w.open_terminal),
        ("Automação IA…", w.open_automation_settings), ("Fila de tarefas…", w.open_task_queue),
    ]:
        add_action(menu, text, callback)
    menu.addSeparator()
    for text, callback in [
        ("Hardware IA", w.open_hardware_intelligence), ("Benchmark IA", w.open_inference_benchmark),
        ("Sistema", w.open_system_diagnostics), ("Validar Windows", w.run_windows_validation),
        ("Recuperação", w.open_recovery), ("Suporte", w.open_support_dialog),
        ("Histórico de checkpoints", w.open_checkpoint_history), ("Atualização", w.check_updates),
    ]:
        add_action(menu, text, callback)
    menu.addSeparator()
    view = menu.addMenu("Exibir")
    w.view_explorer_action = add_action(view, "Explorador de projeto", w.toggle_explorer,
                                       checkable=True, checked=True)
    w.view_assistant_action = add_action(view, "Assistente IA", w.toggle_assistant,
                                        checkable=True, checked=True)
    add_action(view, "Tela inteira", w.toggle_fullscreen)
    add_action(view, "Restaurar disposição", w.reset_layout)
    return menu


def sidebar(w):
    frame = QFrame()
    frame.setObjectName("sidebar")
    frame.setFixedWidth(158)
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(5, 3, 5, 7)
    layout.setSpacing(3)
    w.navigation_group = QButtonGroup(w)
    w.navigation_buttons = {}
    entries = [
        ("Início", "SP_DirHomeIcon"), ("Projeto", "SP_FileIcon"),
        ("Conclusão", "SP_DialogApplyButton"), ("Agente IA", "SP_ComputerIcon"),
        ("Visual Lab", "SP_FileDialogContentsView"), ("Execução Segura", "SP_DriveHDIcon"),
        ("Alterações", "SP_FileDialogInfoView"), ("Editor de Código", "SP_FileDialogDetailedView"),
        ("Gates e Testes", "SP_DialogYesButton"), ("Sistema", "desktop"),
        ("Configuração", "settings"),
    ]
    for title, stock in entries:
        item = button(title, lambda checked=False, section=title: w.navigate(section), stock=stock, name="nav")
        item.setCheckable(True)
        w.navigation_group.addButton(item)
        w.navigation_buttons[title] = item
        layout.addWidget(item)
    w.navigation_buttons["Início"].setChecked(True)
    layout.addStretch()
    brand = QFrame()
    brand.setObjectName("panel")
    inner = QVBoxLayout(brand)
    inner.setContentsMargins(10, 10, 10, 10)
    mark = QLabel()
    mark.setPixmap(reference_asset((27, 514, 115, 49)))
    inner.addWidget(mark)
    inner.addWidget(label("“Projetos inacabados também merecem um final.”", "muted", True))
    inner.addSpacing(8)
    inner.addWidget(label(f"v{APP_VERSION}", "muted"))
    layout.addWidget(brand)
    return frame


def center(w):
    area = QWidget()
    area.setMinimumWidth(650)
    col = QVBoxLayout(area)
    col.setContentsMargins(0, 0, 0, 0)
    col.setSpacing(7)
    w.hero = HeroBanner()
    hero = QVBoxLayout(w.hero)
    hero.setContentsMargins(20, 20, 20, 20)
    hero.setSpacing(6)
    headline = QHBoxLayout()
    title = label("BEM-VINDO À\nFÁBRICA - APP", "title")
    title.setFixedWidth(245)
    headline.addWidget(title)
    brand = QLabel()
    brand.setPixmap(reference_asset((449, 73, 131, 42)))
    headline.addWidget(brand, 0, Qt.AlignTop)
    headline.addStretch()
    hero.addLayout(headline)
    hero.addWidget(label("SUA FÁBRICA LOCAL DE APLICATIVOS POR IA", "accent"))
    hero.addSpacing(4)
    intro = label("Importe um projeto, analise, corrija, teste, valide\na interface e gere um release — tudo com IA local\ne execução segura.")
    intro.setMaximumWidth(380)
    hero.addWidget(intro)
    hero.addStretch()
    actions = QHBoxLayout()
    actions.setSpacing(10)
    actions.addWidget(button("IMPORTAR ZIP", w.import_zip, stock="SP_DirIcon", name="primary"))
    actions.addWidget(button("ABRIR PROJETO", w.open_project, stock="SP_DialogOpenButton"))
    actions.addStretch()
    hero.addLayout(actions)
    col.addWidget(w.hero, 5)
    col.addWidget(cards(w))
    w.lower_splitter = QSplitter(Qt.Horizontal)
    w.lower_splitter.setChildrenCollapsible(False)
    w.explorer_widget = explorer(w)
    w.lower_splitter.addWidget(w.explorer_widget)
    w.lower_splitter.addWidget(workspace_tabs(w))
    w.lower_splitter.setStretchFactor(0, 0)
    w.lower_splitter.setStretchFactor(1, 1)
    w.lower_splitter.setSizes([250, 570])
    w.lower_splitter.setMinimumHeight(145)
    col.addWidget(w.lower_splitter, 3)
    return area


def cards(w):
    area = QWidget()
    area.setFixedHeight(148)
    row = QHBoxLayout(area)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(7)
    project, layout = panel("PROJETO ATUAL", "SP_DirIcon")
    w.project_label = label("Nenhum projeto aberto")
    w.project_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    w.project_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
    w.project_type = label("Tipo detectado: —", "muted", True)
    w.project_status = label("Status: aguardando", "muted", True)
    w.project_path = label("Arraste uma pasta ou ZIP", "muted")
    w.project_path.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    w.project_path.setMaximumHeight(34)
    for item in (w.project_label, w.project_type, w.project_status, w.project_path):
        layout.addWidget(item)
    layout.addStretch()
    row.addWidget(project, 24)
    conclusion, layout = panel("CONCLUSÃO", "SP_DialogApplyButton")
    stats = QHBoxLayout()
    stats.setSpacing(3)
    w.score = CompletionRing()
    stats.addWidget(w.score)
    w.conclusion_details = label("Sem avaliação.\nExecute os gates.", "muted", True)
    w.conclusion_details.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    stats.addWidget(w.conclusion_details, 1)
    layout.addLayout(stats)
    row.addWidget(conclusion, 28)
    sandbox, layout = panel("SANDBOX", "SP_DriveHDIcon")
    w.sandbox_state = label("Execução restrita", "ok")
    layout.addWidget(w.sandbox_state)
    caps = detect_capabilities()
    job = "Job Object disponível" if caps.windows_job_object else "Controle de processos"
    w.sandbox_details = label(f"Cópia temporária do projeto\nTimeout e cancelamento\n{job}\nRede: sem bloqueio no SO", "muted", True)
    w.sandbox_details.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    layout.addWidget(w.sandbox_details)
    layout.addStretch()
    row.addWidget(sandbox, 25)
    gates, layout = panel("GATES", "SP_DialogYesButton")
    layout.setSpacing(3)
    layout.setContentsMargins(10, 8, 10, 8)
    w.gate_summary = label("Aguardando", "ok")
    layout.addWidget(w.gate_summary)
    w.gate_list = label("Nenhum gate executado.", "muted")
    w.gate_list.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    w.gate_list.setMaximumHeight(24)
    layout.addWidget(w.gate_list)
    w.run_gates_btn = button("Executar gates", w.run_gates, name="small")
    w.cancel_gates_btn = button("Cancelar execução", w.cancel_gates, name="small")
    w.cancel_gates_btn.setEnabled(False)
    w.build_release_btn = button("Gerar ZIP portátil", w.build_portable_release, name="small")
    for item in (w.run_gates_btn, w.cancel_gates_btn, w.build_release_btn):
        layout.addWidget(item)
    row.addWidget(gates, 23)
    return area


def explorer(w):
    frame, col = panel("EXPLORADOR DE PROJETO", "SP_FileDialogContentsView")
    frame.setMinimumWidth(180)
    commands = QHBoxLayout()
    for text, callback, stock in [
        ("Novo", w.new_file, "SP_FileIcon"), ("Pasta", w.new_folder, "SP_DirIcon"),
        ("Atualizar", w.refresh_explorer, "SP_BrowserReload"),
    ]:
        commands.addWidget(button(text, callback, stock=stock, name="small"))
    col.addLayout(commands)
    w.tree = QTreeWidget()
    w.tree.setHeaderHidden(True)
    w.tree.setAccessibleName("Arquivos do projeto")
    w.tree.addTopLevelItem(QTreeWidgetItem(["Nenhum projeto aberto"]))
    w.tree.itemDoubleClicked.connect(w._open_tree_item)
    w.tree.setContextMenuPolicy(Qt.CustomContextMenu)
    w.tree.customContextMenuRequested.connect(w.show_explorer_menu)
    col.addWidget(w.tree, 1)
    return frame


def workspace_tabs(w):
    w.content_tabs = QTabWidget()
    w.content_tabs.setMinimumWidth(280)
    w.content_tabs.setDocumentMode(True)
    w.content_tabs.setUsesScrollButtons(True)
    w.terminal = QPlainTextEdit()
    w.terminal.setObjectName("terminal")
    w.terminal.setReadOnly(True)
    w.content_tabs.addTab(w.terminal, "REGISTRO")
    w.content_tabs.setTabToolTip(0, "Registro de eventos e saída dos gates; não é um shell interativo.")
    w.editor_tabs = EditorTabs()
    w.editor_tabs.save_requested.connect(w._save_editor_document)
    w.editor_tabs.ai_requested.connect(w._editor_ask_ai)
    w.content_tabs.addTab(w.editor_tabs, "EDITOR")
    w.agent_log = QPlainTextEdit()
    w.agent_log.setReadOnly(True)
    w.agent_log.setPlainText("Escreva um objetivo no chat (ex.: \"adicione validação de e-mail no cadastro\") "
                             "e a IA trabalha aqui passo a passo: lê, edita, testa e corrige.")
    w.content_tabs.addTab(w.agent_log, "AGENTE")
    w.problems_widget = ProblemsWidget()
    w.problems_widget.problem_activated.connect(w._open_problem)
    w.content_tabs.addTab(w.problems_widget, "PROBLEMAS")
    for attr, title, text in [
        ("gates_log", "GATES", "Nenhum gate executado."),
        ("diff_view", "DIFF", "Nenhuma alteração proposta."),
        ("build_view", "BUILD", "Execute os gates ou gere um ZIP portátil."),
        ("visual_view", "VISUAL", "Abra um HTML no editor e use Visualizar HTML."),
    ]:
        control = QPlainTextEdit()
        control.setReadOnly(True)
        control.setPlainText(text)
        setattr(w, attr, control)
        w.content_tabs.addTab(control, title)
    tools = QWidget()
    tools_row = QHBoxLayout(tools)
    tools_row.setContentsMargins(2, 0, 2, 0)
    tools_row.setSpacing(3)
    tools_row.addWidget(button("HTML", w.preview_html, name="small", tip="Visualizar HTML do editor"))
    tools_row.addWidget(button("Limpar", w.clear_current_output, name="small"))
    w.content_tabs.setCornerWidget(tools)
    return w.content_tabs


def assistant(w):
    area = QWidget()
    area.setMinimumWidth(258)
    area.setMaximumWidth(440)
    outer = QVBoxLayout(area)
    outer.setContentsMargins(0, 0, 0, 0)
    outer.setSpacing(7)
    frame, col = panel("ASSISTENTE IA", "SP_ComputerIcon")
    frame.setObjectName("assistant")
    intro = label("Olá! Sou a Fábrica Intelligence.\n\nPosso analisar seu projeto, corrigir problemas, escrever código e orientar os próximos passos.\n\nPor onde vamos começar?", wrap=True)
    greeting = QHBoxLayout()
    avatar = QLabel()
    avatar.setPixmap(reference_asset((1015, 106, 44, 44)))
    avatar.setFixedSize(44, 44)
    greeting.addWidget(avatar, 0, Qt.AlignTop)
    greeting.addWidget(intro, 1)
    col.addLayout(greeting)
    actions = QGridLayout()
    actions.setSpacing(5)
    for i, (text, callback) in enumerate([
        ("Analisar projeto", w.analyze_project), ("Corrigir erros", w.fix_errors),
        ("Gerar interface", w.generate_ui), ("Explicar código", w.explain_code),
    ]):
        stocks = ["bot", "settings", "image", "code"]
        actions.addWidget(button(text, callback, stock=stocks[i], name="small"), i // 2, i % 2)
    col.addLayout(actions)
    w.chat = QPlainTextEdit()
    w.chat.setReadOnly(True)
    w.chat.setPlaceholderText("As respostas da IA aparecem aqui.")
    w.chat.setMinimumHeight(50)
    col.addWidget(w.chat, 1)
    diff = QHBoxLayout()
    diff.setSpacing(4)
    for attr, text, callback in [("apply_diff_btn", "Aplicar DIFF", w.apply_pending_proposal),
                                ("reject_diff_btn", "Rejeitar", w.reject_pending_proposal),
                                ("rollback_btn", "Rollback", w.rollback_last_transaction)]:
        item = button(text, callback, name="small")
        item.setEnabled(False)
        setattr(w, attr, item)
        diff.addWidget(item)
    col.addLayout(diff)
    prompt = QHBoxLayout()
    prompt.setSpacing(4)
    w.prompt = QLineEdit()
    w.prompt.setAccessibleName("Mensagem para a assistente IA")
    w.prompt.setPlaceholderText("Peça algo à IA…")
    w.prompt.setToolTip("Pedidos viram ações: \"adicione…\", \"corrija os testes\", \"roda os testes\", "
                        "\"desfaz\", \"aplica\". Perguntas vão para o chat.")
    w.prompt.returnPressed.connect(w.send_prompt)
    prompt.addWidget(w.prompt, 1)
    prompt.addWidget(button("Enviar", w.send_prompt, stock="SP_ArrowForward", name="primary"))
    w.cancel_ai_btn = button("Parar", w.cancel_ai, name="small")
    w.cancel_ai_btn.setToolTip("Para de esperar a resposta atual da IA (a janela continua livre).")
    w.cancel_ai_btn.setEnabled(False)
    prompt.addWidget(w.cancel_ai_btn)
    col.addLayout(prompt)
    outer.addWidget(frame, 3)
    activity, layout = panel("ATIVIDADE RECENTE", "SP_FileDialogInfoView")
    activity.setObjectName("activity")
    w.activity_list = QListWidget()
    w.activity_list.setAccessibleName("Atividade recente real")
    w.activity_list.setWordWrap(True)
    w.activity_list.setMinimumHeight(70)
    w.activity_list.setStyleSheet("QListWidget {border:0; font-size:8pt;} QListWidget::item {padding:5px 0;}")
    layout.addWidget(w.activity_list, 1)
    layout.addWidget(button("Ver registro completo", w.show_activity_log, name="small"))
    outer.addWidget(activity, 2)
    return area


def statusbar(w):
    frame = QFrame()
    frame.setObjectName("statusbar")
    frame.setFixedHeight(29)
    row = QHBoxLayout(frame)
    row.setContentsMargins(8, 0, 8, 0)
    w.status_project = label("Projeto: —", "muted")
    w.status_runtime = label("Cópia temporária • Rede sem bloqueio no SO", "muted")
    w.status_clock = label(datetime.now().strftime("%d/%m/%Y   %H:%M"), "muted")
    row.addWidget(w.status_project, 1)
    row.addWidget(w.status_runtime)
    row.addStretch()
    row.addWidget(label("Modo: Desenvolvimento", "muted"))
    row.addWidget(w.status_clock)
    return frame


def setup_shortcuts(w):
    w.desktop_actions = []
    for title, shortcut, callback in [
        ("Abrir projeto", "Ctrl+O", w.open_project), ("Importar ZIP", "Ctrl+Shift+O", w.import_zip),
        ("Novo arquivo", "Ctrl+N", w.new_file), ("Salvar arquivo", "Ctrl+S", w.save_current_file),
        ("Buscar no arquivo", "Ctrl+F", w.focus_editor_search), ("Executar gates", "F5", w.run_gates),
        ("Atualizar explorador", "Ctrl+R", w.refresh_explorer),
        ("Exibir explorador", "F9", w.toggle_explorer), ("Exibir assistente", "F10", w.toggle_assistant),
        ("Tela inteira", "F11", w.toggle_fullscreen), ("Ajuda", "F1", w.open_help),
        ("Focar assistente", "Ctrl+L", w.focus_assistant),
    ]:
        action = QAction(title, w)
        action.setShortcut(QKeySequence(shortcut))
        action.triggered.connect(callback)
        w.addAction(action)
        w.desktop_actions.append(action)
