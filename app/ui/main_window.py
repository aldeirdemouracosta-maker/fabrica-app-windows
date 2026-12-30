import os
import sys
from pathlib import Path
from PySide6.QtCore import QProcess, QTimer
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QFrame,
    QLabel, QPushButton, QPlainTextEdit, QLineEdit, QTreeWidget,
    QTreeWidgetItem, QTabWidget, QProgressBar, QMenu, QComboBox,
)

from app.hardware.monitor import snapshot
from app.ai.client import LocalAIClient
from app.ai.profiles import ProfileManager
from app.ai.router import AIRouter
from app.ai.task_router import TaskRoutingManager
from app.ui.theme import STYLE
from app.core.workspace import WorkspaceManager
from app.agent.service import EngineeringAgent
from app.sandbox.status import detect_capabilities
from app.editor.tabs import EditorTabs
from app.gates.problems_widget import ProblemsWidget
from app.logging.session_log import SessionLogger
from app.core.session_state import SessionStore
from app.core.app_info import APP_NAME, APP_VERSION
from app.onboarding.state import OnboardingState
from app.ai.task_policy import TaskPolicyManager
from app.ai.budget import BudgetManager
from app.audit.ai_audit import AIAuditLogger
from app.privacy.global_mode import GlobalAIModeManager
from app.privacy.project_policy import ProjectPrivacyStore
from app.privacy.external_coordinator import ExternalCallCoordinator
from app.recovery.config_health import ConfigHealthChecker
from app.recovery.crash_marker import CrashMarker
from app.core.background import MainThreadConfirmer
from app.core.paths import AppPaths, default_paths, migrate_legacy_config, migrate_legacy_state
from app.agent.options import agent_options

from app.ui.ai_actions import AIActionsMixin
from app.ui.agent_actions import AgentActionsMixin
from app.ui.project_actions import ProjectActionsMixin
from app.ui.gate_actions import GateActionsMixin
from app.ui.dialog_actions import DialogActionsMixin
from app.update.service import UpdateSchedule
from app.update.watched_repos import WatchedRepoStore


class Panel(QFrame):
    def __init__(self, title=None):
        super().__init__()
        self.setObjectName("panel")
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(14, 12, 14, 12)
        if title:
            lbl = QLabel(title)
            lbl.setStyleSheet("font-weight:700; color:#dff7ff;")
            self.layout.addWidget(lbl)

class MainWindow(AIActionsMixin, AgentActionsMixin, ProjectActionsMixin, GateActionsMixin, DialogActionsMixin, QMainWindow):
    def __init__(self, paths: AppPaths | None = None):
        super().__init__()
        motor = "Rattle + Python" if os.environ.get("FABRICA_RATTLE") else "Python"
        self.setWindowTitle(f"FÁBRICA - APP {APP_VERSION} — Prévia Rattle • {motor}")
        self.resize(1600, 920)
        self.setMinimumSize(1180, 720)
        self.setStyleSheet(STYLE)
        app_root = Path(__file__).resolve().parents[2]
        self.app_root = app_root
        self.paths = (paths or default_paths()).ensure()
        self.home = self.paths.data_dir
        migrated = migrate_legacy_config(app_root / 'config', self.paths)
        migrated += migrate_legacy_state(app_root, self.home)
        cfg = self.paths.config
        logs = self.paths.logs_dir
        self.session_store = SessionStore(cfg('session.json'))
        self.session_logger = SessionLogger(logs)
        self.onboarding_state = OnboardingState(cfg('onboarding.json'))
        self.profile_manager = ProfileManager(cfg('ai_profiles.json'))
        self.profile_manager.ensure_defaults()
        self.task_routing_manager = TaskRoutingManager(cfg('task_routes.json'))
        self.task_policy_manager = TaskPolicyManager(cfg('task_policies.json'))
        self.budget_manager = BudgetManager(
            cfg('api_budget.json'),
            logs / 'api_spend.json'
        )
        self.ai_audit_logger = AIAuditLogger(logs / 'ai_audit.json')
        self.global_ai_mode_manager = GlobalAIModeManager(cfg('global_ai_mode.json'))
        self.project_privacy_store = ProjectPrivacyStore()
        self.config_health_checker = ConfigHealthChecker(self.paths.config_dir)
        self.crash_marker = CrashMarker(logs / 'run_state.json')
        self.repo_store = WatchedRepoStore(cfg('watched_repos.json'))
        self.update_schedule = UpdateSchedule(cfg('update_state.json'))
        self.update_report = None
        self._update_task = None
        self.previous_unclean_exit = self.crash_marker.previous_unclean_exit()
        self.crash_marker.mark_start()
        self.ai_router = AIRouter(
            self.profile_manager,
            self.task_routing_manager,
            self.task_policy_manager,
            self.budget_manager,
            self.ai_audit_logger,
            self.global_ai_mode_manager,
            self.project_privacy_store,
            lambda: self.current_project,
        )
        self.ai = LocalAIClient(self.ai_router)
        # A confirmação de API externa pode ser pedida de uma thread de fundo.
        self.confirm_external = MainThreadConfirmer(self._external_confirm_callback, self)
        self.external_ai = ExternalCallCoordinator(self.ai_router, self.confirm_external)
        self.ai_task = None
        self._health_task = None
        self.ai_action_widgets = []
        self.agent = EngineeringAgent(self.ai, self.external_ai, **agent_options())
        self.current_project = None
        self.workspace = WorkspaceManager(self.paths.workspace_dir)
        self.pending_proposal = None
        self.last_transaction_id = None
        self.gate_thread = None
        self.gate_worker = None
        self.current_stack = 'Desconhecido'

        root = QWidget()
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(10, 8, 10, 8)
        outer.setSpacing(8)
        outer.addLayout(self._topbar())

        body = QHBoxLayout()
        body.setSpacing(10)
        body.addLayout(self._center(), 1)
        body.addWidget(self._assistant_panel())
        outer.addLayout(body, 1)
        outer.addWidget(self._statusbar())

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._refresh_hardware)
        self.timer.start(1500)
        self.health_timer = QTimer(self)
        self.health_timer.timeout.connect(self._refresh_ai_health)
        self.health_timer.start(10000)
        self.refresh_stats()
        self._restore_previous_session()
        self._show_onboarding_if_needed()
        self._warn_previous_unclean_exit()
        QTimer.singleShot(4000, self._auto_check_updates)
        self.log(f"[INFO] {APP_NAME} {APP_VERSION} iniciado.")
        self.log(f"[INFO] Configurações: {self.paths.config_dir} • Dados: {self.paths.data_dir}")
        if migrated:
            self.log(f"[INFO] Configurações migradas da pasta antiga: {', '.join(migrated)}")

    def _topbar(self):
        row = QHBoxLayout()
        brand = QLabel("⚙ FÁBRICA")
        brand.setStyleSheet("font-size:17pt;font-weight:800;color:#31ddff;")
        row.addWidget(brand)

        imp = QPushButton("📁 Importar ZIP")
        imp.setObjectName("primary")
        imp.clicked.connect(self.import_zip)
        row.addWidget(imp)
        opn = QPushButton("▧ Abrir projeto")
        opn.clicked.connect(self.open_project)
        row.addWidget(opn)
        row.addStretch()

        self.ai_state = QLabel("● IA")
        self.ai_profile_lbl = QLabel("Perfil: —")
        self.cpu_lbl = QLabel("CPU --%")
        self.ram_lbl = QLabel("RAM --/-- GB")
        for w in (self.ai_state, self.ai_profile_lbl, self.cpu_lbl, self.ram_lbl):
            row.addWidget(w)

        config_btn = QPushButton("IA / APIs")
        config_btn.clicked.connect(self.open_ai_settings)
        row.addWidget(config_btn)
        self.update_btn = QPushButton("Atualização")
        self.update_btn.setToolTip("Novidades do Fábrica, das dependências do projeto e de repositórios acompanhados")
        self.update_btn.clicked.connect(self.open_updates)
        row.addWidget(self.update_btn)
        history_btn = QPushButton("Histórico")
        history_btn.clicked.connect(self.open_checkpoint_history)
        row.addWidget(history_btn)

        more = QPushButton("☰ Mais")
        menu = QMenu(more)
        menu.addAction("Sessões do agente…", self.open_agent_sessions)
        menu.addAction("Memória do projeto…", self.open_project_memory)
        menu.addAction("Diagnóstico rápido (doctor)…", self.open_doctor)
        menu.addSeparator()
        menu.addAction("Modelos por tarefa…", self.open_task_routing)
        menu.addAction("Políticas IA…", self.open_ai_policies)
        menu.addAction("Benchmark IA…", self.open_inference_benchmark)
        privacy = menu.addMenu("Privacidade")
        privacy.addAction("Modo global (Offline / Híbrido / Cloud)…", self.open_privacy_mode)
        privacy.addAction("Regras deste projeto…", self.open_project_privacy)
        menu.addAction("Auditoria IA…", self.open_ai_audit)
        menu.addSeparator()
        menu.addAction("Gerar ZIP portátil do projeto…", self.build_portable_release)
        menu.addSeparator()
        menu.addAction("Sistema…", self.open_system_diagnostics)
        menu.addAction("Recovery…", self.open_recovery)
        menu.addAction("Pacote de suporte…", self.open_support_dialog)
        if os.name == "nt":
            menu.addAction("Validar Windows", self.run_windows_validation)
        menu.addSeparator()
        menu.addAction("Robô de teste (visível)…", self.start_ui_robot)
        more.setMenu(menu)
        row.addWidget(more)
        return row

    def start_ui_robot(self):
        """Abre o robô em outra janela, com dados e projeto descartáveis."""
        args = ["--robo"] if getattr(sys, "frozen", False) else [str(self.app_root / "run.py"), "--robo"]
        if QProcess.startDetached(sys.executable, args)[0]:
            self.log("[ROBÔ] Aberto em outra janela; o seu projeto não é tocado.")
        else:
            self.log("[ERRO] Não foi possível abrir o robô de teste.")

    def closeEvent(self, event):
        self._save_session()
        try:
            self.crash_marker.mark_clean_exit()
        except Exception:
            pass
        event.accept()

    def _center(self):
        col = QVBoxLayout()
        cards = QHBoxLayout()

        project = Panel("▣  PROJETO ATUAL")
        self.project_label = QLabel("Nenhum projeto aberto")
        project.layout.addWidget(self.project_label)
        self.project_type = QLabel("Tipo detectado: —")
        self.project_status = QLabel("Status: aguardando")
        self.project_path = QLabel("Caminho: —")
        self.project_path.setWordWrap(True)
        project.layout.addWidget(self.project_type)
        project.layout.addWidget(self.project_status)
        project.layout.addWidget(self.project_path)
        cards.addWidget(project)

        conclusion = Panel("◉  CONCLUSÃO")
        self.score = QProgressBar()
        self.score.setRange(0, 100)
        self.score.setValue(0)
        self.score.setFormat("— / 100")
        conclusion.layout.addWidget(self.score)
        self.score_details = QLabel("Execute os gates para calcular.")
        self.score_details.setWordWrap(True)
        conclusion.layout.addWidget(self.score_details)
        cards.addWidget(conclusion)

        sandbox = Panel("⬡  SANDBOX")
        caps = detect_capabilities()
        net = ("✓ Rede bloqueada nos gates" if caps.network_block
               else "⚠ Rede NÃO bloqueada (sudo apt install bubblewrap)")
        self.sandbox_state = QLabel("✓ Cópia temporária • timeout • cancelável\n" + net)
        self.sandbox_state.setWordWrap(True)
        self.sandbox_state.setToolTip(
            "Gates rodam numa cópia temporária do projeto, sem shell, com timeout, "
            "cancelamento e controle da árvore de processos.\n"
            + ("Job Object / limite de memória ativo (Windows)." if caps.windows_job_object
               else "Limite de memória: só no Windows (Job Object).")
        )
        sandbox.layout.addWidget(self.sandbox_state)
        cards.addWidget(sandbox)

        gates = Panel("✓  GATES")
        self.gate_summary = QLabel("Aguardando")
        self.gate_summary.setStyleSheet("font-size:18pt;font-weight:800;")
        gates.layout.addWidget(self.gate_summary)

        self.gate_list = QLabel("Nenhum gate executado.")
        self.gate_list.setWordWrap(True)
        gates.layout.addWidget(self.gate_list)

        self.run_gates_btn = QPushButton("Executar gates")
        self.run_gates_btn.clicked.connect(self.run_gates)
        gates.layout.addWidget(self.run_gates_btn)

        self.cancel_gates_btn = QPushButton("Cancelar execução")
        self.cancel_gates_btn.setEnabled(False)
        self.cancel_gates_btn.clicked.connect(self.cancel_gates)
        gates.layout.addWidget(self.cancel_gates_btn)


        cards.addWidget(gates)
        col.addLayout(cards)

        lower = QHBoxLayout()
        explorer = Panel("⌕  EXPLORADOR DE PROJETO")
        explorer.setMinimumWidth(300)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.addTopLevelItem(QTreeWidgetItem(["Nenhum projeto aberto"]))
        self.tree.itemDoubleClicked.connect(self._open_tree_item)
        explorer.layout.addWidget(self.tree)
        lower.addWidget(explorer, 1)

        tabs = QTabWidget()
        self.center_tabs = tabs

        self.editor_tabs = EditorTabs()
        self.editor_tabs.save_requested.connect(self._save_editor_document)
        self.editor_tabs.ai_requested.connect(self._editor_ask_ai)
        tabs.addTab(self.editor_tabs, "EDITOR")

        self.terminal = QPlainTextEdit()
        self.terminal.setReadOnly(True)
        tabs.addTab(self.terminal, "TERMINAL")
        self.problems_widget = ProblemsWidget()
        self.problems_widget.problem_activated.connect(self._open_problem)
        tabs.addTab(self.problems_widget, "PROBLEMAS")

        self.gates_log = QPlainTextEdit()
        self.gates_log.setReadOnly(True)
        self.gates_log.setPlainText("Nenhum gate executado.")
        tabs.addTab(self.gates_log, "GATES")

        self.diff_view = QPlainTextEdit()
        from app.ui.diff_colors import DiffColors
        self.diff_colors = DiffColors(self.diff_view.document())
        self.diff_view.setReadOnly(True)
        self.diff_view.setPlainText("Nenhuma alteração proposta.")
        tabs.addTab(self.diff_view, "DIFF")

        self.agent_log = QPlainTextEdit()
        self.agent_log.setReadOnly(True)
        self.agent_log.setPlainText(
            "Agente: escreva o objetivo no campo de mensagem e clique em "
            "\"Agente: executar objetivo\" ou \"Agente: até ficar verde\".\n"
            "As edições ficam pendentes até você aplicar o DIFF."
        )
        tabs.addTab(self.agent_log, "AGENTE")

        self.build_view = QPlainTextEdit()
        self.build_view.setReadOnly(True)
        self.build_view.setPlainText("Nenhum gate executado.")
        tabs.addTab(self.build_view, "BUILD")

        lower.addWidget(tabs, 2)
        col.addLayout(lower, 1)
        return col

    def _assistant_panel(self):
        panel = Panel("▣  ASSISTENTE IA")
        panel.setFixedWidth(340)
        intro = QLabel("Escreva um objetivo no campo abaixo e use o Agente. "
                       "Ele lê o projeto, edita e roda os testes; nada é gravado "
                       "sem você aplicar o DIFF.")
        intro.setWordWrap(True)
        intro.setStyleSheet("background:#0b2533;border:1px solid #174c63;border-radius:9px;padding:10px;")
        panel.layout.addWidget(intro)

        for name, fn in (
            ("▶  Agente: executar objetivo", lambda: self.run_agent(green=False)),
            ("✔  Agente: corrigir até os testes passarem", lambda: self.run_agent(green=True)),
        ):
            b = QPushButton(name)
            b.clicked.connect(fn)
            panel.layout.addWidget(b)
            self.ai_action_widgets.append(b)

        grid = QGridLayout()
        for i, (name, fn) in enumerate((
            ("Analisar projeto", self.analyze_project),
            ("Explicar código", self.explain_code),
        )):
            b = QPushButton(name)
            b.clicked.connect(fn)
            grid.addWidget(b, 0, i)
            self.ai_action_widgets.append(b)
        panel.layout.addLayout(grid)

        busy_row = QHBoxLayout()
        self.ai_busy_lbl = QLabel("")
        self.ai_busy_lbl.setWordWrap(True)
        busy_row.addWidget(self.ai_busy_lbl, 1)
        self.cancel_ai_btn = QPushButton("Cancelar IA")
        self.cancel_ai_btn.clicked.connect(self.cancel_ai_task)
        self.cancel_ai_btn.setVisible(False)
        busy_row.addWidget(self.cancel_ai_btn)
        panel.layout.addLayout(busy_row)

        change_grid = QGridLayout()
        approve = QPushButton("Aplicar DIFF")
        approve.clicked.connect(self.apply_pending_proposal)
        reject = QPushButton("Rejeitar DIFF")
        reject.clicked.connect(self.reject_pending_proposal)
        rollback = QPushButton("Rollback")
        rollback.clicked.connect(self.rollback_last_transaction)
        change_grid.addWidget(approve, 0, 0)
        change_grid.addWidget(reject, 0, 1)
        change_grid.addWidget(rollback, 1, 0, 1, 2)
        self.ai_action_widgets.extend([approve, reject, rollback])
        panel.layout.addLayout(change_grid)

        self.chat = QPlainTextEdit()
        self.chat.setReadOnly(True)
        panel.layout.addWidget(self.chat, 1)

        # Como no Claude Code/Codex: o que se digita vai para o agente; "Chat" só conversa.
        self.prompt_mode = QComboBox()
        self.prompt_mode.addItems(["Agente", "Chat"])
        self.prompt_mode.setToolTip("Agente: Enter executa o objetivo nos arquivos (com DIFF para aprovar).\n"
                                    "Chat: Enter só conversa com a IA, sem alterar arquivos.")
        self.prompt_mode.currentTextChanged.connect(self._update_prompt_placeholder)
        self.prompt = QLineEdit()
        self.prompt.returnPressed.connect(self.send_prompt)
        self._update_prompt_placeholder(self.prompt_mode.currentText())
        self.ai_action_widgets.extend([self.prompt_mode, self.prompt])
        prompt_row = QHBoxLayout()
        prompt_row.addWidget(self.prompt_mode)
        prompt_row.addWidget(self.prompt, 1)
        panel.layout.addLayout(prompt_row)
        return panel

    def _update_prompt_placeholder(self, mode):
        self.prompt.setPlaceholderText(
            "Objetivo para o agente (Enter executa • /ajuda = comandos)" if mode == "Agente"
            else "Mensagem para a IA, sem alterar arquivos (Enter envia • /ajuda = comandos)")

    def _statusbar(self):
        frame = QFrame()
        frame.setObjectName("panel")
        row = QHBoxLayout(frame)
        self.status_project = QLabel("Projeto: —")
        row.addWidget(self.status_project)
        row.addStretch()
        return frame

    def log(self, message):
        self.terminal.appendPlainText(message)
        try:
            self.session_logger.write(message)
        except Exception:
            pass

    def refresh_stats(self):
        self._refresh_hardware()
        chat_profile, chat_model = self.ai_router.resolved_target("chat")
        self.ai_profile_lbl.setText(f"Perfil: {chat_profile.name} • {chat_model}")
        self._refresh_ai_health()

    def _refresh_hardware(self):
        s = snapshot()
        self.cpu_lbl.setText(f"CPU {s['cpu_percent']:.0f}%")
        self.ram_lbl.setText(f"RAM {s['ram_used_gb']}/{s['ram_total_gb']} GB")
