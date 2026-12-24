"""Diálogos de configuração, diagnóstico e recuperação.

Mixin de ``MainWindow``: usa os atributos criados em ``MainWindow.__init__``.
"""
from app.core.background import BackgroundTask
from app.update.dialog import UpdatesDialog
from app.update.service import run_checks, automatic_checks_allowed
from app.system.doctor import format_checks, run_doctor
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QLabel, QMessageBox, QPlainTextEdit, QVBoxLayout,
)
from app.agent.memory import MEMORY_FILE, load_memory, save_memory

from app.ai.settings_dialog import AISettingsDialog
from app.ai.task_routing_dialog import TaskRoutingDialog
from app.onboarding.dialog import FirstRunDialog
from app.system.dialog import SystemDiagnosticsDialog
from app.hardware.inference_dialog import InferenceBenchmarkDialog
from app.ai.policy_dialog import AIPolicyDialog
from app.audit.dialog import AIAuditDialog
from app.privacy.dialog import PrivacyModeDialog
from app.privacy.project_dialog import ProjectPrivacyDialog
from app.recovery.dialog import RecoveryDialog
from app.windows.validator import WindowsValidator
from app.support.dialog import SupportDialog



class DialogActionsMixin:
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

    # ----- Atualização e melhorias -----

    def _update_check_fn(self):
        app_root, project, store = self.app_root, self.current_project, self.repo_store
        return lambda: run_checks(app_root, project, store)

    def _set_update_report(self, report):
        self.update_report = report
        n = report.count() if report else 0
        self.update_btn.setText(f"Atualização ({n})" if n else "Atualização")

    def _confirm_online_check(self) -> bool:
        if automatic_checks_allowed(self.global_ai_mode_manager.load()):
            return True
        return QMessageBox.question(
            self, "Modo 100% Offline",
            "O modo de privacidade está em 100% Offline.\n"
            "Acessar a internet só desta vez para buscar atualizações?\n\n"
            "São consultados: o repositório git do Fábrica, os registros de pacotes "
            "(nome das dependências), o OSV.dev (nome e versão) e os repositórios acompanhados. "
            "Nenhum código do projeto é enviado.",
        ) == QMessageBox.Yes

    def _auto_check_updates(self):
        """No máximo 1x por dia e nunca no modo 100% Offline."""
        if self._update_task is not None or not self.update_schedule.due():
            return
        if not automatic_checks_allowed(self.global_ai_mode_manager.load()):
            return
        task = BackgroundTask(self._update_check_fn(), self)

        def done(report):
            self._update_task = None
            self.update_schedule.mark_checked()
            self._set_update_report(report)
            if report.count():
                self.log(f"[ATUALIZAÇÃO] {report.count()} novidade(s). Veja o botão Atualização.")

        def failed(error):
            self._update_task = None
            self.log(f"[ATUALIZAÇÃO] Verificação automática falhou: {error}")

        task.succeeded.connect(done)
        task.failed.connect(failed)
        self._update_task = task.start()

    def open_updates(self):
        dlg = UpdatesDialog(
            self.update_report,
            self._update_check_fn(),
            self.repo_store,
            self.app_root,
            summarize_fn=lambda prompt: self.external_ai.chat(prompt, task="analysis"),
            confirm_online=self._confirm_online_check,
            parent=self,
            project_root=self.current_project,
            ai_chat=lambda prompt, schema=None: self.external_ai.chat(prompt, task="analysis", schema=schema),
        )
        dlg.exec()
        if dlg.report is not self.update_report:
            self.update_schedule.mark_checked()
        self._set_update_report(dlg.report)
        if dlg.agent_goal:
            self.run_agent(green=False, goal=dlg.agent_goal)

    def open_project_memory(self):
        if not self.current_project:
            QMessageBox.information(self, "Memória do projeto", "Abra um projeto primeiro.")
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("Memória do projeto")
        dlg.resize(720, 420)
        lay = QVBoxLayout(dlg)
        lay.addWidget(QLabel(f"Fatos que o agente lê em toda sessão ({MEMORY_FILE}). "
                             "Uma linha por fato; apague o que estiver errado."))
        edit = QPlainTextEdit(load_memory(self.current_project))
        lay.addWidget(edit)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)
        lay.addWidget(buttons)
        if dlg.exec() == QDialog.Accepted:
            save_memory(self.current_project, edit.toPlainText())
            self.log("[INFO] Memória do projeto salva.")

    def open_doctor(self):
        router, project, data_dir = self.ai_router, self.current_project, self.paths.data_dir
        task = BackgroundTask(lambda: run_doctor(router, project, data_dir), self)

        def show(checks):
            self._doctor_task = None
            worst = "ERRO" if any(c.status == "ERRO" for c in checks) else (
                "AVISO" if any(c.status == "AVISO" for c in checks) else "OK")
            title = {"OK": "Tudo certo", "AVISO": "Funciona, com avisos", "ERRO": "Precisa de atenção"}[worst]
            QMessageBox.information(self, f"Diagnóstico — {title}", format_checks(checks))

        task.succeeded.connect(show)
        task.failed.connect(lambda e: QMessageBox.warning(self, "Diagnóstico", str(e)))
        self._doctor_task = task.start()

