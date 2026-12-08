from pathlib import Path
from PySide6.QtCore import QTimer, Qt, QThread
from PySide6.QtWidgets import (
    QMainWindow, QVBoxLayout, QPushButton, QPlainTextEdit,
    QTreeWidgetItem, QFileDialog, QMessageBox
)

from app.hardware.monitor import snapshot
from app.ai.client import LocalAIClient
from app.ai.profiles import ProfileManager
from app.ai.router import AIRouter
from app.ai.settings_dialog import AISettingsDialog
from app.ai.task_router import TaskRoutingManager
from app.ai.task_routing_dialog import TaskRoutingDialog
from app.ui.desktop_theme import STYLE, LIGHT_STYLE
from app.ui.desktop_shell import build_desktop
from app.ui.desktop_actions import DesktopActions
from app.ui.automation_actions import AutomationActions
from app.core.workspace import WorkspaceManager, WorkspaceError
from app.agent.service import EngineeringAgent
from app.agent.options import agent_options
from app.gates.worker import GateWorker
from app.gates.runner import summarize_results
from app.builders.release import ReleaseBuilder
from app.gates.problem_parser import parse_problems
from app.history.dialog import CheckpointHistoryDialog
from app.logging.session_log import SessionLogger
from app.core.session_state import SessionStore, SessionState
from app.core.app_info import APP_VERSION, APP_CHANNEL
from app.core.paths import data_root, migrate_legacy_state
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
from app.core.background import BackgroundTask, MainThreadConfirmer
from app.ai.errors import AIUnavailable, friendly_ai_error
from app.recovery.config_health import ConfigHealthChecker
from app.recovery.crash_marker import CrashMarker
from app.recovery.dialog import RecoveryDialog
from app.windows.validator import WindowsValidator
from app.support.dialog import SupportDialog
from app.editor.document import EditorError, save_document


class MainWindow(AutomationActions, DesktopActions, QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"FÁBRICA - APP {APP_VERSION} — Local AI Software Engineering")
        self.resize(1600, 920)
        self.setMinimumSize(1180, 720)
        self.setStyleSheet(STYLE)
        app_root = Path(__file__).resolve().parents[2]
        self.app_root = app_root
        # Configurações e logs ficam na pasta de dados do usuário (a mesma do terminal),
        # não na pasta do programa — que pode ser somente leitura depois de instalado.
        self.home = data_root()
        self.migrated_state = migrate_legacy_state(app_root, self.home)
        state = self.home
        self.session_store = SessionStore(state / 'config' / 'session.json')
        self.session_logger = SessionLogger(state / 'logs')
        self.onboarding_state = OnboardingState(state / 'config' / 'onboarding.json')
        self.profile_manager = ProfileManager(state / 'config' / 'ai_profiles.json')
        self.profile_manager.ensure_defaults()
        self.task_routing_manager = TaskRoutingManager(state / 'config' / 'task_routes.json')
        self.task_policy_manager = TaskPolicyManager(state / 'config' / 'task_policies.json')
        self.budget_manager = BudgetManager(
            state / 'config' / 'api_budget.json',
            state / 'logs' / 'api_spend.json'
        )
        self.ai_audit_logger = AIAuditLogger(state / 'logs' / 'ai_audit.json')
        self.global_ai_mode_manager = GlobalAIModeManager(state / 'config' / 'global_ai_mode.json')
        self.project_privacy_store = ProjectPrivacyStore()
        self.config_health_checker = ConfigHealthChecker(state / 'config')
        self.crash_marker = CrashMarker(state / 'logs' / 'run_state.json')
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
        # A confirmação de API externa pode ser pedida de dentro da thread de fundo da IA.
        self.external_ai = ExternalCallCoordinator(
            self.ai_router, MainThreadConfirmer(self._external_confirm_callback, self))
        self._ai_task = None
        self.agent = EngineeringAgent(self.ai, self.external_ai, **agent_options())
        self.current_project = None
        self.workspace = WorkspaceManager(state / 'workspace')
        self.pending_proposal = None
        self.last_transaction_id = None
        self.gate_thread = None
        self.gate_worker = None
        self.current_stack = 'Desconhecido'

        self._init_automation()
        build_desktop(self)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh_stats)
        self.timer.start(1500)
        self.refresh_stats()
        self._restore_previous_session()
        self._show_onboarding_if_needed()
        self._warn_previous_unclean_exit()
        self.log(f"[INFO] Fábrica App {APP_VERSION} iniciado.")
        self.log(f"[INFO] Configurações e logs (compartilhados com o terminal): {self.home}")
        if self.migrated_state:
            self.log("[INFO] Configurações antigas copiadas da pasta do programa: "
                     + ", ".join(self.migrated_state))
        self.log("[INFO] Arraste uma pasta ou ZIP para abrir um projeto. F1: ajuda • F5: gates.")


    def toggle_theme(self):
        self.light_theme = not getattr(self, "light_theme", False)
        self.setStyleSheet(LIGHT_STYLE if self.light_theme else STYLE)
        from app.ui.desktop_components import apply_windows_chrome
        apply_windows_chrome(self, not self.light_theme)
        self.refresh_stats()

    def open_help(self):
        from PySide6.QtWidgets import QDialog, QTextBrowser
        dialog = QDialog(self)
        dialog.setWindowTitle("Ajuda — Guia do usuário")
        dialog.resize(850, 650)
        layout = QVBoxLayout(dialog)
        browser = QTextBrowser()
        guide = self.app_root / "docs" / "GUIA-DESKTOP.md"
        if not guide.exists():
            guide = self.app_root / "docs" / "USER-GUIDE.md"
        from PySide6.QtCore import QUrl
        browser.document().setBaseUrl(QUrl.fromLocalFile(str(guide.parent) + "/"))
        browser.setMarkdown(guide.read_text(encoding="utf-8") if guide.exists() else
                            "Abra um projeto ou importe um ZIP. Configure seu provedor em IA / APIs, "
                            "execute os gates e revise o DIFF antes de aplicar alterações.")
        layout.addWidget(browser)
        close = QPushButton("Fechar")
        close.clicked.connect(dialog.accept)
        layout.addWidget(close)
        dialog.exec()

    def navigate(self, section):
        if section in self.navigation_buttons:
            self.navigation_buttons[section].setChecked(True)
        if section == "Sistema":
            self.open_system_diagnostics()
        elif section == "Configuração":
            self.open_ai_settings()
        elif section == "Projeto":
            if self.current_project:
                self.explorer_widget.show()
                self.view_explorer_action.setChecked(True)
                self.tree.setFocus()
            else:
                self.open_project()
        elif section == "Agente IA":
            self.focus_assistant()
        else:
            targets = {"Início": self.terminal, "Conclusão": self.gates_log,
                       "Visual Lab": self.visual_view, "Execução Segura": self.gates_log,
                       "Alterações": self.diff_view, "Editor de Código": self.editor_tabs,
                       "Gates e Testes": self.gates_log}
            self.content_tabs.setCurrentWidget(targets[section])
            if section == "Execução Segura":
                self.log(self.sandbox_details.text())

    def open_ai_settings(self):
        dlg = AISettingsDialog(self.profile_manager, self.ai_router, self)
        dlg.exec()
        self.refresh_stats()

    def open_task_routing(self):
        dlg = TaskRoutingDialog(
            self.profile_manager,
            self.task_routing_manager,
            self.ai_router,
            self
        )
        dlg.exec()
        self.refresh_stats()

    def open_checkpoint_history(self):
        if not self.current_project:
            QMessageBox.information(self, "Histórico", "Abra ou importe um projeto primeiro.")
            return
        CheckpointHistoryDialog(self.current_project, self).exec()

    def _open_problem(self, problem):
        if not self.current_project:
            return
        path = (Path(self.current_project) / problem.file).resolve()
        if Path(self.current_project).resolve() not in path.parents:
            QMessageBox.warning(self, "Problema", "O arquivo precisa estar dentro do projeto atual.")
            return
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
        self._restore_desktop_layout(state)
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
                desktop_sizes=self.desktop_splitter.sizes(),
                explorer_sizes=self.lower_splitter.sizes(),
                assistant_visible=not self.assistant_widget.isHidden(),
                explorer_visible=not self.explorer_widget.isHidden(),
                light_theme=getattr(self, "light_theme", False),
            )
            self.session_store.save(state)
        except Exception as e:
            self.log(f"[SESSÃO] Falha ao salvar sessão: {e}")

    def check_updates(self):
        # Preview: somente consulta. Não baixa nem instala automaticamente.
        checker = UpdateChecker(APP_VERSION, releases_api=
                                "https://api.github.com/repos/aldeirdemouracosta-maker/fabrica-app-windows/releases/latest")
        info = checker.check()
        if info.error:
            QMessageBox.information(
                self,
                "Atualização",
                f"FÁBRICA - APP {APP_VERSION} ({APP_CHANNEL})\n\n"
                f"Não foi possível consultar a última release: {info.error}"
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
        if getattr(self, "_ai_task", None) is not None:
            self._ai_task.cancel()
        if self.gate_thread is not None and self.gate_thread.isRunning():
            self.cancel_gates()
            QMessageBox.information(self, "Execução em andamento",
                                    "Cancelamento solicitado. Aguarde a conclusão e feche novamente.")
            event.ignore()
            return
        if not self._confirm_discard_edits():
            event.ignore()
            return
        self._save_session()
        try:
            self.crash_marker.mark_clean_exit()
        except Exception:
            pass
        event.accept()

    def _confirm_discard_edits(self):
        dirty = [self.editor_tabs.widget(i).state for i in range(self.editor_tabs.count())
                 if self.editor_tabs.widget(i).state and self.editor_tabs.widget(i).state.dirty]
        if not dirty:
            return True
        return QMessageBox.question(self, "Alterações não salvas",
                                    "Há arquivos com alterações não salvas. Descartar alterações?",
                                    QMessageBox.Yes | QMessageBox.No,
                                    QMessageBox.No) == QMessageBox.Yes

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
            self.home / "config" / "inference_benchmarks.json",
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
        dlg = SupportDialog(self.app_root, self, state_root=self.home)
        dlg.exec()




    def preview_html(self):
        from PySide6.QtWidgets import QTextBrowser
        editor = self.editor_tabs.current_editor()
        if not editor or editor.state.path.suffix.lower() not in (".html", ".htm"):
            QMessageBox.information(self, "Visual Lab", "Abra um arquivo HTML no editor primeiro.")
            return
        if isinstance(self.visual_view, QPlainTextEdit):
            index = self.content_tabs.indexOf(self.visual_view)
            self.content_tabs.removeTab(index)
            self.visual_view.deleteLater()
            self.visual_view = QTextBrowser()
            self.content_tabs.insertTab(index, self.visual_view, "VISUAL")
        self.visual_view.setHtml(editor.editor.toPlainText())
        self.content_tabs.setCurrentWidget(self.visual_view)


    def log(self, message):
        self.terminal.appendPlainText(message)
        if hasattr(self, "activity_list") and message.startswith("["):
            from datetime import datetime
            self.activity_list.insertItem(0, f"{datetime.now():%H:%M}  {message}")
            while self.activity_list.count() > 50:
                self.activity_list.takeItem(self.activity_list.count() - 1)
        try:
            self.session_logger.write(message)
        except Exception:
            pass

    def refresh_stats(self):
        s = snapshot()
        self.cpu_lbl.setText(f"CPU\n{s['cpu_percent']:.0f}%")
        self.ram_lbl.setText(f"RAM\n{s['ram_used_gb']}/{s['ram_total_gb']} GB")
        profile = self.profile_manager.get_active()
        mode = "LOCAL" if not profile.requires_key else "API"
        self.ai_state.setText(f"IA {mode} CONFIGURADA")
        chat_profile, chat_model = self.ai_router.resolved_target("chat")
        self.ai_profile_lbl.setText(chat_profile.name)
        self.ai_profile_lbl.setToolTip(f"Perfil: {chat_profile.name} • Modelo: {chat_model}")
        self.ai_state.setToolTip("Use IA / APIs → Testar conexão para verificar o provedor.")
        self.ai_state.setStyleSheet("color:" + ("#8a5b00" if getattr(self, "light_theme", False) else "#ffca4a") + ";font-weight:700;")
        from datetime import datetime
        self.status_clock.setText(datetime.now().strftime("%d/%m/%Y   %H:%M"))

    def _load_project_info(self, info):
        self.current_project = info.root
        self.sync_change_actions()
        self.project_label.setText(info.name)
        self.project_type.setText(f"Tipo detectado: {info.stack}")
        self.current_stack = info.stack
        self.project_status.setText("Status: pronto para análise")
        self.project_path.setText(self.project_path.fontMetrics().elidedText(str(info.root), Qt.ElideMiddle, 170))
        self.project_path.setToolTip(str(info.root))
        self.status_project.setText(f"Projeto: {info.name}")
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
        from app.ui.desktop_components import icon
        root_item.setIcon(0, icon(self.tree, "SP_DirIcon"))
        self.tree.addTopLevelItem(root_item)

        item_map = {root: root_item}
        for p, _depth in self.workspace.tree_entries(root):
            parent_item = item_map.get(p.parent, root_item)
            item = QTreeWidgetItem([p.name])
            item.setData(0, Qt.UserRole, str(p))
            item.setIcon(0, icon(self.tree, "SP_DirIcon" if p.is_dir() else "SP_FileIcon"))
            parent_item.addChild(item)
            if p.is_dir():
                item_map[p] = item
        root_item.setExpanded(True)

    def open_project(self):
        if self.gate_thread is not None:
            QMessageBox.information(self, "Projeto", "Aguarde ou cancele os gates antes de trocar de projeto.")
            return
        path = QFileDialog.getExistingDirectory(self, "Abrir projeto")
        if not path:
            return
        if not self._confirm_discard_edits():
            return
        try:
            info = self.workspace.open_project(path)
            self.log("[OK] Checkpoint de abertura criado em .fabrica/checkpoints/")
            self._reset_project_state(info.root)
            self._load_project_info(info)
            QTimer.singleShot(0, self.automation_project_opened)   # automação ao abrir
        except Exception as e:
            QMessageBox.critical(self, "Erro ao abrir projeto", str(e))
            self.log(f"[ERRO] {e}")

    def import_zip(self):
        if self.gate_thread is not None:
            QMessageBox.information(self, "Projeto", "Aguarde ou cancele os gates antes de importar.")
            return
        path, _ = QFileDialog.getOpenFileName(self, "Importar ZIP", filter="ZIP (*.zip)")
        if not path:
            return
        if not self._confirm_discard_edits():
            return
        try:
            self.log(f"[INFO] Importando ZIP: {path}")
            info = self.workspace.import_zip(path)
            self.log("[OK] Checkpoint de importação criado em .fabrica/checkpoints/")
            self._reset_project_state(info.root)
            self._load_project_info(info)
            QTimer.singleShot(0, self.automation_project_opened)   # automação ao abrir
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

    def _reset_project_state(self, new_root):
        if self.current_project and Path(self.current_project).resolve() == Path(new_root).resolve():
            return
        self.pending_proposal = None
        self.last_transaction_id = None
        self.sync_change_actions()
        for widget in list(self.editor_tabs._by_path.values()):
            self.editor_tabs.removeTab(self.editor_tabs.indexOf(widget))
            widget.deleteLater()
        self.editor_tabs._by_path.clear()
        self.diff_view.setPlainText("Nenhuma alteração proposta.")
        self.gate_summary.setText("Aguardando")
        self.gate_list.setText("Nenhum gate executado.")
        self.gates_log.setPlainText("Nenhum gate executado.")
        self.build_view.setPlainText("Execute os gates ou gere um ZIP portátil.")
        self.problems_widget.set_problems([])
        self.score.setValue(0)
        self.score.setFormat("Aguardando gates")
        self.conclusion_details.setText("Execute os gates para avaliar o projeto.")

    def _open_tree_item(self, item, column):
        raw = item.data(0, Qt.UserRole)
        if not raw:
            return
        path = Path(raw)
        if not path.is_file():
            return
        try:
            self.editor_tabs.open_file(path)
            self.content_tabs.setCurrentWidget(self.editor_tabs)
            self.log(f"[EDITOR] Arquivo aberto: {path}")
        except EditorError as e:
            QMessageBox.information(self, "Editor", str(e))
        except Exception as e:
            QMessageBox.critical(self, "Editor", str(e))

    def _save_editor_document(self, state, text):
        if not self.current_project:
            return
        try:
            if Path(self.current_project).resolve() not in state.path.resolve().parents:
                raise EditorError("O arquivo precisa estar dentro do projeto atual.")
            # checkpoint before manual save
            checkpoint = self.workspace.create_checkpoint(
                self.current_project, reason="editor-save"
            )
            save_document(state, text)
            editor = self.editor_tabs.editor_for_path(state.path)
            if editor:
                editor.mark_saved(text)
                self.editor_tabs._sync_title(state.path, editor)
            self.invalidate_validation()
            self.log(f"[EDITOR] Arquivo salvo: {state.path}")
            self.log(f"[EDITOR] Checkpoint: {checkpoint}")
            self.automation_file_saved(state.path)
        except Exception as e:
            self.log(f"[EDITOR:ERRO] {e}")
            QMessageBox.critical(self, "Falha ao salvar", str(e))

    def _editor_ask_ai(self, state, text):
        if not self.current_project:
            return
        if state.dirty:
            QMessageBox.information(self, "Salvar antes de revisar", "Salve o arquivo antes de pedir uma proposta à IA. A revisão usa os arquivos salvos do projeto.")
            return

        rel = state.path.relative_to(self.current_project).as_posix()
        request = self.prompt.text().strip()
        if not request:
            request = (
                f"Revise e melhore o arquivo {rel}. Preserve o comportamento existente, "
                "corrija problemas claros e retorne a proposta no formato exigido."
            )

        self.prompt.setText(request)
        self.log(f"[EDITOR→IA] Solicitando revisão de {rel}")
        project = self.current_project

        def work():
            self._require_ai("fix", "O provedor configurado para correções não está disponível. Verifique IA / APIs e Modelos por tarefa.")
            proposal = self.agent.propose(project, request)
            return proposal, self.agent.preview_diff(project, proposal)

        def done(result):
            proposal, diff = result
            self._show_proposal(proposal, diff, f"IA: proposta para {rel} preparada. Revise a aba DIFF e use Aplicar DIFF.")

        def failed(e):
            self.pending_proposal = None
            self.sync_change_actions()
            self.log(f"[EDITOR→IA:ERRO] {e}")
            self._ai_error_box("Falha na IA", e)

        self._run_ai(f"revisando {rel}", work, done, failed, project=project)

    def analyze_project(self):
        if not self.current_project:
            QMessageBox.information(self, "Analisar projeto", "Abra ou importe um projeto primeiro.")
            return
        project = self.current_project

        def work():
            self._require_ai("analysis", "O provedor configurado para análise não está disponível. Verifique IA / APIs e Modelos por tarefa.")
            return self.agent.analyze(project)

        def done(answer):
            self.chat.appendPlainText("IA:\n" + answer.strip())
            self.log("[OK] Análise concluída.")

        def failed(e):
            self.log(f"[ERRO] Análise falhou: {e}")
            self._ai_error_box("Falha na análise", e)

        self.log("[AGENTE] Construindo contexto e analisando projeto...")
        self._run_ai("analisando o projeto", work, done, failed, project=project)

    def fix_errors(self, checked=False, *, task="fix"):
        if not self.current_project:
            QMessageBox.information(self, "Corrigir erros", "Abra ou importe um projeto primeiro.")
            return

        request = self.prompt.text().strip()
        if not request:
            request = "Encontre e corrija os problemas mais evidentes do projeto sem alterar sua arquitetura desnecessariamente."
        failures = self._gate_failures_text() if task == "fix" else ""
        if failures:
            request += ("\n\nRESULTADO DA ÚLTIMA EXECUÇÃO DOS GATES (corrija estas falhas; "
                        "não remova nem enfraqueça testes):\n" + failures)
            self.log("[AGENTE] As falhas da última execução dos gates foram incluídas no pedido.")
        project = self.current_project

        def work():
            self._require_ai(task, "O provedor configurado para correções não está disponível. Verifique IA / APIs e Modelos por tarefa.")
            proposal = self.agent.propose(project, request, task=task)
            return proposal, self.agent.preview_diff(project, proposal)

        def done(result):
            proposal, diff = result
            self._show_proposal(
                proposal, diff,
                f"IA: proposta preparada — {proposal.summary}\n"
                f"Arquivos: {len(proposal.changes)}. Revise a aba DIFF antes de aplicar.")
            self.log("[OK] DIFF gerado. Nenhum arquivo foi alterado.")

        def failed(e):
            self.pending_proposal = None
            self.sync_change_actions()
            self.log(f"[ERRO] Não foi possível gerar proposta: {e}")
            self._ai_error_box("Falha ao gerar DIFF", e)

        self.log("[AGENTE] Solicitando proposta de correção à IA...")
        self._run_ai("preparando a proposta de alteração", work, done, failed, project=project)

    def generate_ui(self):
        if not self.current_project:
            QMessageBox.information(self, "Gerar interface", "Abra ou importe um projeto primeiro.")
            return
        self.prompt.setText("Melhore a interface mantendo a arquitetura atual e sem remover funcionalidades existentes.")
        self.fix_errors(task="ui")

    def explain_code(self):
        current_editor = self.editor_tabs.current_editor()
        state = current_editor.state if current_editor else None
        if state is None:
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

        def work():
            self._require_ai("code", "o provedor configurado para código não está disponível. Verifique IA / APIs.")
            return self.external_ai.chat(prompt, task="code")

        def failed(e):
            if isinstance(e, AIUnavailable):
                self.chat.appendPlainText(f"IA: {e}")
            else:
                self.chat.appendPlainText(f"IA: erro ao explicar código: {friendly_ai_error(e)}")

        self._run_ai(f"explicando {rel}", work,
                     lambda answer: self.chat.appendPlainText("IA:\n" + answer.strip()), failed)

    def apply_pending_proposal(self):
        if not self.pending_proposal or not self.current_project:
            QMessageBox.information(self, "Aplicar DIFF", "Não há proposta pendente.")
            return

        if not self._confirm_discard_edits():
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
            tx_id = self.agent.apply(self.current_project, self.pending_proposal)
            self.last_transaction_id = tx_id
            self.log(f"[OK] Alterações aplicadas. Transação: {tx_id}")
            self.chat.appendPlainText(
                f"IA: alterações aplicadas com backup. Transação {tx_id}. "
                "Use Rollback para desfazer."
            )
            self.pending_proposal = None
            self.sync_change_actions()
            self.diff_view.setPlainText("Alterações aplicadas ao projeto.")
            self._reload_open_editors()
            self.invalidate_validation()
            info = self.workspace.inspect_project(self.current_project)
            self._load_project_info(info)
        except Exception as e:
            self.log(f"[ERRO] Falha ao aplicar alterações: {e}")
            QMessageBox.critical(self, "Falha ao aplicar", str(e))

    def reject_pending_proposal(self):
        self.pending_proposal = None
        self.sync_change_actions()
        self.diff_view.setPlainText("Proposta rejeitada. Nenhum arquivo foi alterado.")
        self.log("[INFO] Proposta rejeitada.")

    def rollback_last_transaction(self):
        if not self.last_transaction_id or not self.current_project:
            QMessageBox.information(self, "Rollback", "Não há transação desta sessão para desfazer.")
            return
        if not self._confirm_discard_edits():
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
            self.sync_change_actions()
            self._reload_open_editors()
            self.invalidate_validation()
            info = self.workspace.inspect_project(self.current_project)
            self._load_project_info(info)
        except Exception as e:
            self.log(f"[ERRO] Rollback falhou: {e}")
            QMessageBox.critical(self, "Rollback falhou", str(e))

    def _reload_open_editors(self):
        for editor in self.editor_tabs._by_path.values():
            if editor.state and editor.state.path.is_file():
                path = editor.state.path
                editor.open_file(path)
                self.editor_tabs._sync_title(path, editor)


    def run_gates(self):
        if not self.current_project:
            QMessageBox.information(self, "Gates", "Abra ou importe um projeto primeiro.")
            return
        if self.gate_thread is not None:
            QMessageBox.information(self, "Gates", "Já existe uma execução em andamento.")
            return
        if any(self.editor_tabs.widget(i).state and self.editor_tabs.widget(i).state.dirty
               for i in range(self.editor_tabs.count())):
            QMessageBox.information(self, "Gates", "Salve as alterações do editor antes de executar os gates. A validação usa os arquivos salvos.")
            return

        self.run_gates_btn.setEnabled(False)
        self.cancel_gates_btn.setEnabled(True)
        self.gate_summary.setText("Executando...")
        self.score.setValue(0)
        self.score.setFormat("Executando gates...")
        self.conclusion_details.setText("Avaliação em andamento.")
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

        self.gate_worker.finished.connect(self.gate_worker.deleteLater)
        self.gate_worker.failed.connect(self.gate_worker.deleteLater)
        self.gate_worker.cancelled.connect(self.gate_worker.deleteLater)
        self.gate_worker.finished.connect(self.gate_thread.quit)
        self.gate_worker.failed.connect(self.gate_thread.quit)
        self.gate_worker.cancelled.connect(self.gate_thread.quit)
        self.gate_thread.finished.connect(self._gates_cleanup)
        self.gate_thread.start()

    def _gate_progress(self, gate_name):
        self.log(f"[GATES] Executando: {gate_name}")
        self.gate_list.setText(f"Executando: {gate_name}")

    def _gates_finished(self, results, report_path):
        self.last_gate_results = (self.current_project, list(results))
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

        self.gate_list.setText(f"{summary.get('total', 0)} verificações — ver Gates")
        self.gate_list.setToolTip("\n".join(lines))
        total = summary.get("total", 0)
        passed = summary.get("PASS", 0)
        self.score.setValue(round(100 * passed / total) if total else 0)
        self.score.setFormat(f"{passed} / {total} gates aprovados")
        self.conclusion_details.setText("\n".join(lines) or "Nenhum gate disponível.")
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
        self.automation_gates_finished(results)

    def _gates_failed(self, message):
        self._gates_origin = None
        self.score.setFormat("Erro nos gates")
        self.conclusion_details.setText(message)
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
        self._gates_origin = None
        self.score.setFormat("Gates cancelados")
        self.conclusion_details.setText("Avaliação cancelada pelo usuário.")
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
        if self.gate_thread is not None:
            self.gate_thread.deleteLater()
        self.gate_worker = None
        self.gate_thread = None

    def send_prompt(self):
        text = self.prompt.text().strip()
        if not text:
            return
        if self._ai_busy():
            return
        if self.handle_chat_intent(text):
            return
        self.chat.appendPlainText(f"Você: {text}")

        def work():
            self._require_ai("chat", "o provedor configurado para chat não está disponível. Verifique IA / APIs.")
            return self.external_ai.chat(text, task="chat")

        def done(answer):
            self.chat.appendPlainText("IA: " + answer.strip())
            if self.prompt.text().strip() == text:
                self.prompt.clear()

        def failed(e):
            if isinstance(e, AIUnavailable):
                self.chat.appendPlainText(f"IA: {e}")
            else:
                self.chat.appendPlainText(f"IA: erro de conexão: {friendly_ai_error(e)}")

        self._run_ai("respondendo", work, done, failed)

    # ----- IA em segundo plano: a janela não trava enquanto o modelo responde -----

    def _ai_busy(self) -> bool:
        task = getattr(self, "_ai_task", None)
        if task is not None and task.is_running():
            QMessageBox.information(self, "IA ocupada",
                                    "A IA ainda está respondendo ao pedido anterior. Aguarde ou use o botão Parar.")
            return True
        return False

    def _require_ai(self, task, message):
        """Roda na thread de fundo: a checagem de saúde também é uma chamada de rede."""
        if not self.ai.health(task):
            raise AIUnavailable(message)

    def _run_ai(self, label, work, done, failed, project=None, on_progress=None, quiet=False):
        """Executa ``work`` fora da thread da interface e entrega o resultado na UI.
        Resultados de um projeto que foi trocado no meio do caminho são descartados.
        Com ``on_progress``, ``work(task)`` recebe a tarefa (task.report / task.cancelled).
        ``quiet``: automações por evento não mostram aviso se a IA estiver ocupada."""
        if quiet and getattr(self, "_ai_task", None) is not None and self._ai_task.is_running():
            return None
        if self._ai_busy():
            return None
        self.log(f"[IA] {label}…")
        self.chat.appendPlainText(f"IA: ⏳ {label}…")
        task = BackgroundTask(work, self, pass_task=on_progress is not None)
        if on_progress is not None:
            task.progress.connect(on_progress)

        def finish(callback, value):
            if task is self._ai_task:
                self._ai_task = None
                self._set_ai_running(False)
            if project is not None and project != self.current_project:
                self.log("[IA] Resultado descartado: o projeto foi trocado.")
                return
            callback(value)

        task.succeeded.connect(lambda result: finish(done, result))
        task.failed.connect(lambda error: finish(failed, error))
        self._ai_task = task.start()
        self._set_ai_running(True)
        return task

    def cancel_ai(self):
        task = getattr(self, "_ai_task", None)
        if task is None or not task.is_running():
            return
        task.cancel()
        self._ai_task = None
        self._set_ai_running(False)
        self.chat.appendPlainText("IA: pedido cancelado (a resposta, se chegar, será ignorada).")
        self.log("[IA] Pedido cancelado pelo usuário.")
        self.automation_ai_cancelled()

    def _set_ai_running(self, running):
        button = getattr(self, "cancel_ai_btn", None)
        if button is not None:
            button.setEnabled(running)

    def _gate_failures_text(self, limit=4000):
        """Saída dos gates que falharam na última execução deste projeto (para a IA)."""
        project, results = getattr(self, "last_gate_results", (None, []))
        if project != self.current_project:
            return ""
        parts = [f"[{r.name}: {r.status}]\n{(r.output or '').strip()[-1500:]}"
                 for r in results if r.status in ("FAIL", "ERROR")]
        return "\n\n".join(parts)[-limit:]

    def _show_proposal(self, proposal, diff, message):
        self.pending_proposal = proposal
        self.sync_change_actions()
        self.diff_view.setPlainText(diff or "A proposta não gera diferença textual.")
        self.chat.appendPlainText(message)

    def _ai_error_box(self, title, error):
        if isinstance(error, AIUnavailable):
            QMessageBox.warning(self, "IA offline", str(error))
        else:
            QMessageBox.critical(self, title, friendly_ai_error(error))
