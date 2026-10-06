"""Diálogos de configuração, diagnóstico e recuperação.

Mixin de ``MainWindow``: usa os atributos criados em ``MainWindow.__init__``.
"""
from PySide6.QtWidgets import (
    QMessageBox,
)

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
