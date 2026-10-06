import os
from pathlib import Path
from PySide6.QtCore import QTimer, Qt, QThread
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QFrame,
    QLabel, QPushButton, QPlainTextEdit, QLineEdit, QTreeWidget,
    QTreeWidgetItem, QFileDialog, QMessageBox, QTabWidget, QProgressBar
)

from app.hardware.monitor import snapshot
from app.ai.client import LocalAIClient
from app.ai.profiles import ProfileManager
from app.ai.router import AIRouter
from app.ai.settings_dialog import AISettingsDialog
from app.ai.task_router import TaskRoutingManager
from app.ai.task_routing_dialog import TaskRoutingDialog
from app.ui.theme import STYLE
from app.core.workspace import WorkspaceManager, WorkspaceError
from app.agent.service import EngineeringAgent
from app.agent.proposal import ProposalError, ChangeProposal
from app.agent.overlay import Overlay
from app.agent.session import AgentSession, AGENT_SCHEMA, gates_on_overlay
from app.gates.worker import GateWorker
from app.gates.runner import summarize_results, conclusion_score
from app.sandbox.status import detect_capabilities
from app.builders.release import ReleaseBuilder
from app.editor.widget import EditorWidget
from app.editor.tabs import EditorTabs
from app.gates.problem_parser import parse_problems
from app.gates.problems_widget import ProblemsWidget
from app.history.dialog import CheckpointHistoryDialog
from app.logging.session_log import SessionLogger
from app.core.session_state import SessionStore, SessionState
from app.core.app_info import APP_NAME, APP_VERSION, APP_CHANNEL
from app.update.checker import UpdateChecker
from app.onboarding.state import OnboardingState
from app.onboarding.dialog import FirstRunDialog
from app.system.dialog import SystemDiagnosticsDialog
from app.hardware.intelligence_dialog import HardwareIntelligenceDialog
from app.hardware.inference_dialog import InferenceBenchmarkDialog
from app.ai.task_policy import TaskPolicyManager
from app.ai.budget import BudgetManager
from app.audit.ai_audit import AIAuditLogger
from app.ai.policy_dialog import AIPolicyDialog
from app.audit.dialog import AIAuditDialog
from app.privacy.global_mode import GlobalAIModeManager
from app.privacy.project_policy import ProjectPrivacyStore
from app.privacy.dialog import PrivacyModeDialog
from app.privacy.project_dialog import ProjectPrivacyDialog
from app.privacy.external_coordinator import ExternalCallCoordinator
from app.recovery.config_health import ConfigHealthChecker
from app.recovery.crash_marker import CrashMarker
from app.recovery.dialog import RecoveryDialog
from app.windows.validator import WindowsValidator
from app.support.dialog import SupportDialog
from app.editor.document import EditorError, save_document
from app.core.background import BackgroundTask, MainThreadConfirmer
from app.core.paths import AppPaths, default_paths, migrate_legacy_config
import requests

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

class MainWindow(QMainWindow):
    def __init__(self, paths: AppPaths | None = None):
        super().__init__()
        self.setWindowTitle(f"FÁBRICA - APP {APP_VERSION} — Local AI Software Engineering")
        self.resize(1600, 920)
        self.setMinimumSize(1180, 720)
        self.setStyleSheet(STYLE)
        app_root = Path(__file__).resolve().parents[2]
        self.app_root = app_root
        self.paths = (paths or default_paths()).ensure()
        migrated = migrate_legacy_config(app_root / 'config', self.paths)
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
        self.agent = EngineeringAgent(self.ai, self.external_ai)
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
        self.log(f"[INFO] {APP_NAME} {APP_VERSION} iniciado.")
        self.log(f"[INFO] Configurações: {self.paths.config_dir} • Dados: {self.paths.data_dir}")
        if migrated:
            self.log(f"[INFO] Configurações migradas da pasta antiga: {', '.join(migrated)}")

    def _topbar(self):
        row = QHBoxLayout()
        brand = QLabel("⚙  FÁBRICA - APP")
        brand.setStyleSheet("font-size:19pt;font-weight:800;color:#31ddff;")
        row.addWidget(brand)
        row.addWidget(QLabel("IDEIAS EM APLICATIVOS REAIS • IA LOCAL"))
        row.addStretch()
        self.ai_state = QLabel("● IA")
        self.ai_profile_lbl = QLabel("Perfil: —")
        self.cpu_lbl = QLabel("CPU --%")
        self.gpu_lbl = QLabel("GPU LOCAL")
        self.ram_lbl = QLabel("RAM --/-- GB")
        for w in (self.ai_state, self.ai_profile_lbl, self.cpu_lbl, self.gpu_lbl, self.ram_lbl):
            row.addWidget(w)
        config_btn = QPushButton("IA / APIs")
        config_btn.clicked.connect(self.open_ai_settings)
        row.addWidget(config_btn)

        routing_btn = QPushButton("Modelos por tarefa")
        routing_btn.clicked.connect(self.open_task_routing)
        row.addWidget(routing_btn)

        history_btn = QPushButton("Histórico")
        history_btn.clicked.connect(self.open_checkpoint_history)
        row.addWidget(history_btn)

        update_btn = QPushButton("Atualização")
        update_btn.clicked.connect(self.check_updates)
        row.addWidget(update_btn)

        system_btn = QPushButton("Sistema")
        system_btn.clicked.connect(self.open_system_diagnostics)
        row.addWidget(system_btn)

        hw_btn = QPushButton("Hardware IA")
        hw_btn.clicked.connect(self.open_hardware_intelligence)
        row.addWidget(hw_btn)

        bench_btn = QPushButton("Benchmark IA")
        bench_btn.clicked.connect(self.open_inference_benchmark)
        row.addWidget(bench_btn)

        policy_btn = QPushButton("Políticas IA")
        policy_btn.clicked.connect(self.open_ai_policies)
        row.addWidget(policy_btn)

        audit_btn = QPushButton("Auditoria IA")
        audit_btn.clicked.connect(self.open_ai_audit)
        row.addWidget(audit_btn)

        privacy_btn = QPushButton("Privacidade")
        privacy_btn.clicked.connect(self.open_privacy_mode)
        row.addWidget(privacy_btn)

        project_privacy_btn = QPushButton("Privacidade Projeto")
        project_privacy_btn.clicked.connect(self.open_project_privacy)
        row.addWidget(project_privacy_btn)

        recovery_btn = QPushButton("Recovery")
        recovery_btn.clicked.connect(self.open_recovery)
        row.addWidget(recovery_btn)

        if os.name == "nt":
            win_btn = QPushButton("Validar Windows")
            win_btn.clicked.connect(self.run_windows_validation)
            row.addWidget(win_btn)

        support_btn = QPushButton("Suporte")
        support_btn.clicked.connect(self.open_support_dialog)
        row.addWidget(support_btn)
        return row

    def open_ai_settings(self):
        dlg = AISettingsDialog(self.profile_manager, self.ai_router, self)
        dlg.exec()
        self.ai_router.forget_server_info()
        self.refresh_stats()

    def open_task_routing(self):
        dlg = TaskRoutingDialog(
            self.profile_manager,
            self.task_routing_manager,
            self.ai_router,
            self
        )
        dlg.exec()
        self.ai_router.forget_server_info()
        self.refresh_stats()

    def open_checkpoint_history(self):
        if not self.current_project:
            QMessageBox.information(self, "Histórico", "Abra ou importe um projeto primeiro.")
            return
        dlg = CheckpointHistoryDialog(self.current_project, self)
        dlg.exec()
        if dlg.restored:
            self.log("[HISTÓRICO] Projeto restaurado a partir de checkpoint.")
            self._reload_project_from_disk()

    def _reload_project_from_disk(self):
        """Atualiza explorador e editor depois de mudanças nos arquivos."""
        info = self.workspace.inspect_project(self.current_project)
        self._load_project_info(info)
        dirty = self.editor_tabs.reload_from_disk()
        if dirty:
            self.log("[EDITOR] Abas com edições não salvas não foram recarregadas: " + ", ".join(dirty))

    def _open_problem(self, problem):
        if not self.current_project:
            return
        path = (Path(self.current_project) / problem.file).resolve()
        if not path.exists():
            QMessageBox.warning(self, "Problema", f"Arquivo não encontrado: {problem.file}")
            return
        try:
            self.editor_tabs.open_file_at_line(path, problem.line, problem.column)
            self.log(f"[PROBLEMAS] Abrindo {problem.file}:{problem.line}:{problem.column}")
        except Exception as e:
            QMessageBox.warning(self, "Problema", str(e))

    def _restore_previous_session(self):
        state = self.session_store.load()
        try:
            self.resize(state.window_width, state.window_height)
        except Exception:
            pass

        if state.project_path:
            project = Path(state.project_path)
            if project.exists() and project.is_dir():
                try:
                    info = self.workspace.inspect_project(project)
                    self._load_project_info(info)
                    for raw in state.open_files or []:
                        p = Path(raw)
                        if p.exists() and p.is_file():
                            try:
                                self.editor_tabs.open_file(p)
                            except Exception:
                                pass
                    if state.active_file:
                        active = Path(state.active_file)
                        if active.exists():
                            try:
                                self.editor_tabs.open_file(active)
                            except Exception:
                                pass
                    self.log("[SESSÃO] Sessão anterior restaurada.")
                except Exception as e:
                    self.log(f"[SESSÃO] Não foi possível restaurar projeto: {e}")

    def _save_session(self):
        try:
            state = SessionState(
                project_path=str(self.current_project) if self.current_project else None,
                open_files=self.editor_tabs.open_paths() if hasattr(self, "editor_tabs") else [],
                active_file=self.editor_tabs.active_path() if hasattr(self, "editor_tabs") else None,
                window_width=self.width(),
                window_height=self.height(),
            )
            self.session_store.save(state)
        except Exception as e:
            self.log(f"[SESSÃO] Falha ao salvar sessão: {e}")

    def check_updates(self):
        # Preview: somente consulta. Não baixa nem instala automaticamente.
        checker = UpdateChecker(APP_VERSION, releases_api=None)
        info = checker.check()
        if info.error:
            QMessageBox.information(
                self,
                "Atualização",
                f"FÁBRICA - APP {APP_VERSION} ({APP_CHANNEL})\n\n"
                "Atualização automática ainda não está configurada. "
                "A função já está preparada para um endpoint de releases."
            )
            return
        if info.available:
            QMessageBox.information(
                self, "Atualização",
                f"Nova versão disponível: {info.latest_version}"
            )
        else:
            QMessageBox.information(
                self, "Atualização",
                "Você está usando a versão mais recente conhecida."
            )

    def closeEvent(self, event):
        self._save_session()
        try:
            self.crash_marker.mark_clean_exit()
        except Exception:
            pass
        event.accept()

    def _show_onboarding_if_needed(self):
        if self.onboarding_state.completed():
            return
        dlg = FirstRunDialog(
            self.profile_manager,
            self.ai_router,
            self.onboarding_state,
            self
        )
        dlg.exec()
        self.refresh_stats()

    def open_system_diagnostics(self):
        dlg = SystemDiagnosticsDialog(self)
        dlg.exec()

    def open_hardware_intelligence(self):
        dlg = HardwareIntelligenceDialog(
            self.ai_router,
            self.task_routing_manager,
            self
        )
        dlg.exec()
        self.refresh_stats()

    def open_inference_benchmark(self):
        dlg = InferenceBenchmarkDialog(
            self.ai_router,
            self.task_routing_manager,
            self.paths.config("inference_benchmarks.json"),
            self
        )
        dlg.exec()
        self.refresh_stats()

    def open_ai_policies(self):
        dlg = AIPolicyDialog(
            self.profile_manager,
            self.task_policy_manager,
            self.budget_manager,
            self
        )
        dlg.exec()

    def open_ai_audit(self):
        dlg = AIAuditDialog(
            self.ai_audit_logger,
            self.budget_manager,
            self
        )
        dlg.exec()

    def open_privacy_mode(self):
        dlg = PrivacyModeDialog(self.global_ai_mode_manager, self)
        dlg.exec()
        self.refresh_stats()

    def open_project_privacy(self):
        if not self.current_project:
            QMessageBox.information(self, "Privacidade do Projeto", "Abra um projeto primeiro.")
            return
        dlg = ProjectPrivacyDialog(
            self.project_privacy_store,
            self.current_project,
            self
        )
        dlg.exec()

    def _external_confirm_callback(self, request):
        answer = QMessageBox.question(
            self,
            "Confirmar chamada externa",
            f"Esta operação usará API externa.\n\n"
            f"Perfil: {request.profile_name}\n"
            f"Modelo: {request.model}\n"
            f"Tarefa: {request.task}\n\n"
            "Deseja continuar?"
        )
        return answer == QMessageBox.Yes

    def open_recovery(self):
        dlg = RecoveryDialog(self.config_health_checker, self)
        dlg.exec()

    def _warn_previous_unclean_exit(self):
        if not self.previous_unclean_exit:
            return
        issues = [x for x in self.config_health_checker.scan() if x.status != "OK"]
        text = "A execução anterior não terminou de forma limpa."
        if issues:
            text += "\n\nTambém foram encontrados arquivos de configuração que precisam de atenção."
        text += "\n\nUse o botão Recovery para verificar/restaurar configurações."
        QMessageBox.warning(self, "Recuperação", text)

    def run_windows_validation(self):
        report = WindowsValidator(self.app_root).run()
        lines = [f"Validação Windows — {report.overall}", ""]
        for c in report.checks:
            lines.append(f"{c.status:4}  {c.name}")
            lines.append(f"      {c.details}")
        QMessageBox.information(
            self,
            "Validação Windows",
            "\n".join(lines[:60])
        )

    def open_support_dialog(self):
        dlg = SupportDialog(self.app_root, self.paths, self)
        dlg.exec()

    def _center(self):
        col = QVBoxLayout()
        hero = QFrame()
        hero.setObjectName("hero")
        h = QHBoxLayout(hero)
        h.setContentsMargins(24, 20, 24, 20)

        left = QVBoxLayout()
        title = QLabel("BEM-VINDO À\nFÁBRICA - APP")
        title.setObjectName("title")
        left.addWidget(title)
        subtitle = QLabel("SUA FÁBRICA LOCAL DE APLICATIVOS POR IA")
        subtitle.setObjectName("accent")
        left.addWidget(subtitle)
        left.addWidget(QLabel("Importe um projeto, analise, corrija, teste, valide a interface\ne gere um release — tudo com IA local e execução segura."))

        buttons = QHBoxLayout()
        imp = QPushButton("📁  IMPORTAR ZIP")
        imp.setObjectName("primary")
        imp.clicked.connect(self.import_zip)
        opn = QPushButton("▧  ABRIR PROJETO")
        opn.clicked.connect(self.open_project)
        buttons.addWidget(imp)
        buttons.addWidget(opn)
        buttons.addStretch()
        left.addLayout(buttons)
        h.addLayout(left, 1)

        col.addWidget(hero)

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
        self.sandbox_state = QLabel("● Execução restrita ativa")
        self.sandbox_state.setObjectName("ok")
        sandbox.layout.addWidget(self.sandbox_state)

        job_line = "✓ Job Object / limite de memória (Windows)" if caps.windows_job_object else "– Job Object disponível somente no Windows"
        self.sandbox_details = QLabel(
            "✓ Cópia temporária do projeto\n"
            "✓ Controle da árvore de processos\n"
            "✓ Timeout + cancelamento manual\n"
            "✓ shell=False\n"
            f"{job_line}\n"
            + ("✓ Rede bloqueada nos gates" if caps.network_block
               else "⚠ Rede: não bloqueada (instale bubblewrap: sudo apt install bubblewrap)")
        )
        self.sandbox_details.setWordWrap(True)
        sandbox.layout.addWidget(self.sandbox_details)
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

        self.build_release_btn = QPushButton("Gerar ZIP portátil")
        self.build_release_btn.clicked.connect(self.build_portable_release)
        gates.layout.addWidget(self.build_release_btn)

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
        panel.setFixedWidth(330)
        intro = QLabel("Agente de programação local.\nEscreva um objetivo abaixo e use os botões do Agente;\nele lê o projeto, edita e roda os testes. Nada é gravado\nsem você aplicar o DIFF.")
        intro.setWordWrap(True)
        intro.setStyleSheet("background:#0b2533;border:1px solid #174c63;border-radius:9px;padding:12px;")
        panel.layout.addWidget(intro)

        grid = QGridLayout()
        actions = [
            ("Analisar projeto", self.analyze_project),
            ("Corrigir erros", self.fix_errors),
            ("Gerar interface", self.generate_ui),
            ("Explicar código", self.explain_code),
            ("Agente: executar objetivo", lambda: self.run_agent(green=False)),
            ("Agente: até ficar verde", lambda: self.run_agent(green=True)),
        ]
        for i, (name, fn) in enumerate(actions):
            b = QPushButton(name)
            b.clicked.connect(fn)
            grid.addWidget(b, i//2, i%2)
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

        panel.layout.addStretch()

        self.chat = QPlainTextEdit()
        self.chat.setReadOnly(True)
        self.chat.setMaximumHeight(170)
        panel.layout.addWidget(self.chat)

        self.prompt = QLineEdit()
        self.prompt.setPlaceholderText("Digite sua mensagem...")
        self.prompt.returnPressed.connect(self.send_prompt)
        self.ai_action_widgets.append(self.prompt)
        panel.layout.addWidget(self.prompt)
        return panel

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

    def _refresh_ai_health(self):
        """Verifica a IA numa thread de fundo; nunca bloqueia a interface."""
        if self._health_task is not None and self._health_task.is_running():
            return
        task = BackgroundTask(self.ai.health, self)
        task.succeeded.connect(self._set_ai_online)
        task.failed.connect(lambda _e: self._set_ai_online(False))
        self._health_task = task.start()

    def _set_ai_online(self, online):
        profile = self.profile_manager.get_active()
        mode = "LOCAL" if not profile.requires_key else "API"
        self.ai_state.setText(f"● IA {mode} ATIVA" if online else f"● IA {mode} OFFLINE")
        self.ai_state.setStyleSheet("color:#12efaa;font-weight:700;" if online else "color:#ffca4a;font-weight:700;")

    # ----- Execução de IA em segundo plano -----

    def _run_ai(self, label, fn, on_success, show_dialog_on_error=True, on_progress=None,
                ai_task_name="chat"):
        """Roda ``fn`` (chamada bloqueante à IA) fora da thread da interface.

        Com ``on_progress``, ``fn`` recebe a tarefa (``task.report``/``task.cancelled``).
        """
        if self.ai_task is not None:
            QMessageBox.information(self, "IA", "A IA já está trabalhando. Aguarde ou cancele.")
            return None
        self.log(f"[IA] {label}...")
        task = BackgroundTask(fn, self, pass_task=on_progress is not None)
        if on_progress is not None:
            task.progress.connect(on_progress)
        self.ai_task = task
        self._set_ai_busy(label)

        def done(result):
            if self._finish_ai_task(task):
                on_success(result)

        def fail(error):
            if self._finish_ai_task(task):
                self._report_ai_error(label, error, show_dialog_on_error, ai_task_name)

        task.succeeded.connect(done)
        task.failed.connect(fail)
        return task.start()

    def _finish_ai_task(self, task) -> bool:
        if self.ai_task is not task:
            return False
        self.ai_task = None
        self._set_ai_busy(None)
        return True

    def _set_ai_busy(self, label):
        busy = label is not None
        for w in self.ai_action_widgets:
            w.setEnabled(not busy)
        self.ai_busy_lbl.setText(f"⏳ IA trabalhando: {label}" if busy else "")
        self.cancel_ai_btn.setVisible(busy)

    def cancel_ai_task(self):
        task = self.ai_task
        if task is None:
            return
        task.cancel()
        self._finish_ai_task(task)
        self.log("[IA] Cancelado. A resposta em andamento será descartada.")
        self.chat.appendPlainText("IA: operação cancelada.")

    def _report_ai_error(self, label, error, show_dialog, ai_task_name="chat"):
        if isinstance(error, requests.ConnectionError):
            profile, _model = self.ai_router.resolved_target(ai_task_name)
            text = (f"Não foi possível conectar à IA em {profile.base_url}. "
                    "Verifique se o servidor está rodando (botão IA / APIs).")
        elif isinstance(error, requests.Timeout):
            text = "A IA demorou demais para responder (timeout do perfil)."
        else:
            text = str(error)
        self.log(f"[IA:ERRO] {label}: {text}")
        self.chat.appendPlainText(f"IA: erro em '{label}': {text}")
        if show_dialog:
            QMessageBox.critical(self, f"Falha: {label}", text)

    def _request_proposal(self, label, request):
        project = self.current_project

        def work():
            proposal = self.agent.propose(project, request)
            diff = self.agent.preview_diff(project, proposal)
            return project, proposal, diff, self.agent.last_context_note

        self._run_ai(label, work, self._show_proposal, ai_task_name="fix")

    def _show_proposal(self, result):
        project, proposal, diff, context_note = result
        if context_note:
            self.log(f"[IA:AVISO] {context_note}")
        if project != self.current_project:
            self.log("[IA] Proposta descartada: o projeto foi trocado durante a geração.")
            return
        self.pending_proposal = proposal
        self.diff_view.setPlainText(diff or "A proposta não gera diferença textual.")
        self.chat.appendPlainText(
            f"IA: proposta preparada — {proposal.summary}\n"
            f"Arquivos: {len(proposal.changes)}. Revise a aba DIFF antes de aplicar."
        )
        self.log("[OK] DIFF gerado. Nenhum arquivo foi alterado.")

    def _load_project_info(self, info):
        self.current_project = info.root
        self.project_label.setText(info.name)
        self.project_type.setText(f"Tipo detectado: {info.stack}")
        self.current_stack = info.stack
        self.project_status.setText("Status: pronto para análise")
        self.project_path.setText(f"Caminho: {info.root}")
        self.status_project.setText(f"Projeto: {info.name}")
        self.gate_summary.setText("Aguardando")
        self.gate_list.setText("Nenhum gate executado.")
        self.score.setValue(0)
        self.score.setFormat("— / 100")
        self.score_details.setText("Execute os gates para calcular.")
        self._populate_tree(info.root)

        manifests = ", ".join(info.manifests) if info.manifests else "nenhum manifesto principal"
        self.log(f"[INFO] Projeto carregado: {info.root}")
        self.log(f"[INFO] Stack: {info.stack}")
        self.log(f"[INFO] Arquivos detectados: {info.file_count}")
        self.log(f"[INFO] Manifests: {manifests}")

    def _populate_tree(self, root: Path):
        self.tree.clear()
        root_item = QTreeWidgetItem([root.name])
        root_item.setData(0, Qt.UserRole, str(root))
        self.tree.addTopLevelItem(root_item)

        item_map = {root: root_item}
        for p, _depth in self.workspace.tree_entries(root):
            parent_item = item_map.get(p.parent, root_item)
            item = QTreeWidgetItem([p.name])
            item.setData(0, Qt.UserRole, str(p))
            parent_item.addChild(item)
            if p.is_dir():
                item_map[p] = item
        root_item.setExpanded(True)

    def open_project(self):
        path = QFileDialog.getExistingDirectory(self, "Abrir projeto")
        if not path:
            return
        try:
            info = self.workspace.open_project(path)
            self._load_project_info(info)
            self.log("[OK] Checkpoint criado em .fabrica/checkpoints/ (botão Histórico).")
        except Exception as e:
            QMessageBox.critical(self, "Erro ao abrir projeto", str(e))
            self.log(f"[ERRO] {e}")

    def import_zip(self):
        path, _ = QFileDialog.getOpenFileName(self, "Importar ZIP", filter="ZIP (*.zip)")
        if not path:
            return
        try:
            self.log(f"[INFO] Importando ZIP: {path}")
            info = self.workspace.import_zip(path)
            self._load_project_info(info)
            QMessageBox.information(
                self,
                "Importação concluída",
                f"Projeto importado com segurança.\n\n{info.root}"
            )
        except WorkspaceError as e:
            QMessageBox.warning(self, "ZIP recusado", str(e))
            self.log(f"[SEGURANÇA] {e}")
        except Exception as e:
            QMessageBox.critical(self, "Falha na importação", str(e))
            self.log(f"[ERRO] {e}")

    def _open_tree_item(self, item, column):
        raw = item.data(0, Qt.UserRole)
        if not raw:
            return
        path = Path(raw)
        if not path.is_file():
            return
        try:
            self.editor_tabs.open_file(path)
            self.log(f"[EDITOR] Arquivo aberto: {path}")
        except EditorError as e:
            QMessageBox.information(self, "Editor", str(e))
        except Exception as e:
            QMessageBox.critical(self, "Editor", str(e))

    def _save_editor_document(self, state, text):
        if not self.current_project:
            return
        try:
            # checkpoint before manual save
            checkpoint = self.workspace.create_checkpoint(
                self.current_project, reason="editor-save"
            )
            save_document(state, text)
            editor = self.editor_tabs.editor_for_path(state.path)
            if editor:
                editor.mark_saved(text)
            self.log(f"[EDITOR] Arquivo salvo: {state.path}")
            self.log(f"[EDITOR] Checkpoint: {checkpoint}")
        except Exception as e:
            self.log(f"[EDITOR:ERRO] {e}")
            QMessageBox.critical(self, "Falha ao salvar", str(e))

    def _editor_ask_ai(self, state, text):
        if not self.current_project:
            return
        rel = state.path.relative_to(self.current_project).as_posix()
        request = self.prompt.text().strip()
        if not request:
            request = (
                f"Revise e melhore o arquivo {rel}. Preserve o comportamento existente, "
                "corrija problemas claros e retorne a proposta no formato exigido."
            )
        self.prompt.setText(request)
        self._request_proposal(f"Revisão de {rel}", request)

    def analyze_project(self):
        if not self.current_project:
            QMessageBox.information(self, "Analisar projeto", "Abra ou importe um projeto primeiro.")
            return
        project = self.current_project
        self._run_ai(
            "Análise do projeto",
            lambda: self.agent.analyze(project),
            lambda answer: (self.chat.appendPlainText("IA:\n" + answer.strip()),
                            self.agent.last_context_note
                            and self.log(f"[IA:AVISO] {self.agent.last_context_note}"),
                            self.log("[OK] Análise concluída.")),
            ai_task_name="analysis",
        )

    def fix_errors(self):
        if not self.current_project:
            QMessageBox.information(self, "Corrigir erros", "Abra ou importe um projeto primeiro.")
            return
        request = self.prompt.text().strip()
        if not request:
            request = "Encontre e corrija os problemas mais evidentes do projeto sem alterar sua arquitetura desnecessariamente."
        self._request_proposal("Proposta de correção", request)

    def generate_ui(self):
        if not self.current_project:
            QMessageBox.information(self, "Gerar interface", "Abra ou importe um projeto primeiro.")
            return
        self.prompt.setText("Melhore a interface mantendo a arquitetura atual e sem remover funcionalidades existentes.")
        self.fix_errors()

    # ----- Agente com ferramentas -----

    def run_agent(self, green: bool):
        if not self.current_project:
            QMessageBox.information(self, "Agente", "Abra ou importe um projeto primeiro.")
            return
        goal = self.prompt.text().strip()
        if not goal:
            if not green:
                QMessageBox.information(self, "Agente", "Escreva o objetivo no campo de mensagem.")
                return
            goal = "Faça todos os gates (compilação e testes) passarem sem remover testes."
        if self.pending_proposal is not None:
            answer = QMessageBox.question(
                self, "Agente", "Há um DIFF pendente. Descartá-lo e iniciar o agente?")
            if answer != QMessageBox.Yes:
                return
            self.pending_proposal = None
        self.prompt.clear()

        project, stack = self.current_project, self.current_stack
        ctx_tokens, max_tokens = self.ai_router.context_budget("code")
        self.agent_log.setPlainText(
            f"OBJETIVO: {goal}\nModo: {'até ficar verde' if green else 'objetivo'} • "
            f"contexto {ctx_tokens} tokens\n"
        )
        self.center_tabs.setCurrentWidget(self.agent_log)
        self.chat.appendPlainText(f"Você (agente): {goal}")

        def work(task):
            confirmed = []

            def chat_fn(prompt):
                # Confirma API externa uma vez por sessão, não a cada passo.
                if confirmed:
                    return self.ai_router.chat_confirmed_external(prompt, task="code", schema=AGENT_SCHEMA)
                answer = self.external_ai.chat(prompt, task="code", schema=AGENT_SCHEMA)
                confirmed.append(True)
                return answer

            session = AgentSession(
                chat_fn, Overlay(project),
                gates_fn=gates_on_overlay(stack),
                context_tokens=ctx_tokens, max_tokens=max_tokens,
                green_mode=green, on_event=task.report,
                should_stop=lambda: task.cancelled,
            )
            return project, session.run(goal)

        self._run_ai("Agente", work, self._agent_finished, on_progress=self._agent_event,
                     ai_task_name="code")

    def _agent_event(self, event):
        kind = event.get("type")
        if kind == "thinking":
            self.ai_busy_lbl.setText(f"⏳ Agente: pensando (passo {event['step']})…")
        elif kind == "gates":
            self.ai_busy_lbl.setText("⏳ Agente: rodando gates…")
        elif kind == "step":
            st = event["step"]
            mark = "✓" if st.ok else "✖"
            text = f"\n{mark} Passo {st.number}: {st.action} {st.args_preview()}"
            if st.thought:
                text += f"\n   💭 {st.thought}"
            obs = st.observation if len(st.observation) <= 1500 else st.observation[:1500] + " […]"
            text += "\n   " + obs.replace("\n", "\n   ")
            self.agent_log.appendPlainText(text)
            self.log(f"[AGENTE] passo {st.number}: {st.action} {'ok' if st.ok else 'erro'}")

    def _agent_finished(self, result):
        project, res = result
        labels = {"finished": "CONCLUÍDO", "max_steps": "LIMITE DE PASSOS",
                  "cancelled": "CANCELADO", "error": "INTERROMPIDO"}
        gates = {True: "verdes", False: "com falhas", None: "não executados"}[res.gates_green]
        self.agent_log.appendPlainText(
            f"\n=== {labels.get(res.status, res.status)} — {res.summary}\n"
            f"Gates: {gates} • Arquivos alterados: {len(res.changes)}"
        )
        self.log(f"[AGENTE] {res.status}: {res.summary}")
        if project != self.current_project:
            self.log("[AGENTE] Resultado descartado: o projeto foi trocado.")
            return
        if not res.changes:
            self.chat.appendPlainText(f"Agente: {res.summary} (nenhuma alteração proposta).")
            return
        self.pending_proposal = ChangeProposal(summary=f"Agente: {res.summary}", changes=res.changes)
        self.diff_view.setPlainText(res.diff)
        self.center_tabs.setCurrentWidget(self.diff_view)
        self.chat.appendPlainText(
            f"Agente: {res.summary}\nGates {gates}. {len(res.changes)} arquivo(s) alterado(s). "
            "Revise a aba DIFF e use Aplicar DIFF ou Rejeitar DIFF."
        )

    def explain_code(self):
        current_editor = self.editor_tabs.current_editor()
        state = current_editor.state if current_editor else None
        if state is None or not self.current_project:
            self.chat.appendPlainText("IA: abra um arquivo no Editor primeiro.")
            return
        rel = state.path.relative_to(self.current_project).as_posix()
        selected = current_editor.editor.textCursor().selectedText().strip()
        focus = selected if selected else state.current_text[:12000]
        prompt = (
            f"Explique o código abaixo do arquivo {rel} em português, de forma objetiva. "
            "Destaque função, fluxo, riscos e pontos de melhoria. Não proponha alteração automática.\n\n"
            + focus
        )
        self._run_ai(
            f"Explicação de {rel}",
            lambda: self.external_ai.chat(prompt, task="code"),
            lambda answer: self.chat.appendPlainText("IA:\n" + answer.strip()),
            show_dialog_on_error=False,
            ai_task_name="code",
        )

    def apply_pending_proposal(self):
        if not self.pending_proposal or not self.current_project:
            QMessageBox.information(self, "Aplicar DIFF", "Não há proposta pendente.")
            return

        answer = QMessageBox.question(
            self,
            "Confirmar alterações",
            "Aplicar o DIFF revisado ao projeto?\n\n"
            "Um backup transacional será criado antes da escrita."
        )
        if answer != QMessageBox.Yes:
            return

        try:
            checkpoint = self.workspace.create_checkpoint(self.current_project, reason="antes-da-ia")
            self.log(f"[HISTÓRICO] Checkpoint antes da IA: {checkpoint.name}")
            tx_id = self.agent.apply(self.current_project, self.pending_proposal)
            self.last_transaction_id = tx_id
            self.log(f"[OK] Alterações aplicadas. Transação: {tx_id}")
            self.chat.appendPlainText(
                f"IA: alterações aplicadas com backup. Transação {tx_id}. "
                "Use Rollback para desfazer."
            )
            self.pending_proposal = None
            self._reload_project_from_disk()
        except Exception as e:
            self.log(f"[ERRO] Falha ao aplicar alterações: {e}")
            QMessageBox.critical(self, "Falha ao aplicar", str(e))

    def reject_pending_proposal(self):
        self.pending_proposal = None
        self.diff_view.setPlainText("Proposta rejeitada. Nenhum arquivo foi alterado.")
        self.log("[INFO] Proposta rejeitada.")

    def rollback_last_transaction(self):
        if not self.last_transaction_id or not self.current_project:
            QMessageBox.information(self, "Rollback", "Não há transação desta sessão para desfazer.")
            return
        answer = QMessageBox.question(
            self,
            "Confirmar rollback",
            f"Desfazer a transação {self.last_transaction_id}?"
        )
        if answer != QMessageBox.Yes:
            return
        try:
            self.agent.rollback(self.current_project, self.last_transaction_id)
            self.log(f"[OK] Rollback concluído: {self.last_transaction_id}")
            self.chat.appendPlainText("IA: rollback concluído.")
            self.last_transaction_id = None
            self._reload_project_from_disk()
        except Exception as e:
            self.log(f"[ERRO] Rollback falhou: {e}")
            QMessageBox.critical(self, "Rollback falhou", str(e))


    def run_gates(self):
        if not self.current_project:
            QMessageBox.information(self, "Gates", "Abra ou importe um projeto primeiro.")
            return
        if self.gate_thread is not None:
            QMessageBox.information(self, "Gates", "Já existe uma execução em andamento.")
            return

        self.run_gates_btn.setEnabled(False)
        self.cancel_gates_btn.setEnabled(True)
        self.gate_summary.setText("Executando...")
        self.gate_list.setText("Preparando gates...")
        self.log("[GATES] Execução iniciada.")

        self.gate_thread = QThread(self)
        self.gate_worker = GateWorker(self.current_project, self.current_stack, timeout_s=90)
        self.gate_worker.moveToThread(self.gate_thread)

        self.gate_thread.started.connect(self.gate_worker.run)
        self.gate_worker.progress.connect(self._gate_progress)
        self.gate_worker.finished.connect(self._gates_finished)
        self.gate_worker.failed.connect(self._gates_failed)
        self.gate_worker.cancelled.connect(self._gates_cancelled)

        self.gate_worker.finished.connect(self.gate_thread.quit)
        self.gate_worker.failed.connect(self.gate_thread.quit)
        self.gate_worker.cancelled.connect(self.gate_thread.quit)
        self.gate_thread.finished.connect(self._gates_cleanup)
        self.gate_thread.start()

    def _gate_progress(self, gate_name):
        self.log(f"[GATES] Executando: {gate_name}")
        self.gate_list.setText(f"Executando: {gate_name}")

    def _gates_finished(self, results, report_path):
        summary = summarize_results(results)
        self.gate_summary.setText(
            f"{summary.get('PASS',0)} PASS / {summary.get('total',0)}"
        )

        lines = []
        for r in results:
            icon = "✓" if r.status == "PASS" else ("–" if r.status == "SKIP" else "✖")
            lines.append(f"{icon} {r.name}: {r.status}")

            self.log(f"[GATE:{r.status}] {r.name} ({r.duration_s}s)")
            if r.output:
                self.log(r.output[-2000:])

        self.gate_list.setText("\n".join(lines))

        score = conclusion_score(results)
        if score is None:
            self.score.setValue(0)
            self.score.setFormat("— / 100")
            self.score_details.setText("Nenhum gate aplicável foi executado.")
        else:
            self.score.setValue(score)
            self.score.setFormat(f"{score} / 100")
            self.score_details.setText(
                f"{summary.get('PASS', 0)} de {summary['total'] - summary.get('SKIP', 0)} "
                "gates executados passaram (SKIP não conta)."
            )
        self.log(f"[GATES] Relatório salvo em: {report_path}")

        problems = []
        for r in results:
            if r.status in ("FAIL", "ERROR") and r.output:
                problems.extend(parse_problems(r.output, r.name, self.current_project))
        self.problems_widget.set_problems(problems)
        self.gates_log.setPlainText("\n".join(f"{r.name}: {r.status}\n{r.output}\n" for r in results))

        details = []
        for r in results:
            cmd = " ".join(r.command) if r.command else "(checagem interna)"
            details.append(
                f"## {r.name}\nSTATUS: {r.status}\nCOMANDO: {cmd}\n"
                f"TEMPO: {r.duration_s}s\n\n{r.output}\n"
            )
        self.build_view.setPlainText("\n\n".join(details))

    def _gates_failed(self, message):
        self.gate_summary.setText("ERRO")
        self.gate_list.setText(message)
        self.log(f"[GATES:ERRO] {message}")

    def cancel_gates(self):
        if self.gate_worker is None:
            return
        self.log("[GATES] Cancelamento solicitado pelo usuário.")
        self.gate_list.setText("Cancelando execução...")
        self.gate_worker.request_cancel()

    def _gates_cancelled(self):
        self.gate_summary.setText("CANCELADO")
        self.gate_list.setText("Execução cancelada pelo usuário.")
        self.log("[GATES] Execução cancelada.")

    def build_portable_release(self):
        if not self.current_project:
            QMessageBox.information(self, "Release", "Abra ou importe um projeto primeiro.")
            return

        folder = QFileDialog.getExistingDirectory(self, "Escolher pasta para release")
        if not folder:
            return

        try:
            artifact = ReleaseBuilder(self.current_project).build_portable_zip(Path(folder))
            self.log(f"[BUILD] ZIP portátil: {artifact.path}")
            self.log(f"[BUILD] SHA-256: {artifact.sha256}")
            self.build_view.setPlainText(
                f"RELEASE PORTÁTIL GERADO\n\n"
                f"Arquivo: {artifact.path}\n"
                f"Tamanho: {artifact.size} bytes\n"
                f"SHA-256: {artifact.sha256}\n"
            )
            QMessageBox.information(self, "Release concluído", f"ZIP criado:\n{artifact.path}")
        except Exception as e:
            self.log(f"[BUILD:ERRO] {e}")
            QMessageBox.critical(self, "Falha no release", str(e))

    def _gates_cleanup(self):
        self.run_gates_btn.setEnabled(True)
        self.cancel_gates_btn.setEnabled(False)
        if self.gate_worker is not None:
            self.gate_worker.deleteLater()
        if self.gate_thread is not None:
            self.gate_thread.deleteLater()
        self.gate_worker = None
        self.gate_thread = None

    def send_prompt(self):
        text = self.prompt.text().strip()
        if not text:
            return
        self.chat.appendPlainText(f"Você: {text}")
        self.prompt.clear()
        self._run_ai(
            "Chat",
            lambda: self.external_ai.chat(text, task="chat"),
            lambda answer: self.chat.appendPlainText("IA: " + answer.strip()),
            show_dialog_on_error=False,
        )
