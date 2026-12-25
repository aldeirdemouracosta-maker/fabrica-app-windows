
from __future__ import annotations

from PySide6.QtWidgets import QDialog, QVBoxLayout, QPlainTextEdit, QLabel

class AIAuditDialog(QDialog):
    def __init__(self, audit_logger, budget_manager, parent=None):
        super().__init__(parent)
        self.audit = audit_logger
        self.budget = budget_manager
        self.setWindowTitle("Auditoria de IA")
        self.resize(900, 620)

        outer = QVBoxLayout(self)
        tok_in, tok_out = self.budget.tokens_today()
        limit = self.budget.load_config().max_daily_tokens
        outer.addWidget(QLabel(
            f"Gasto estimado hoje: US$ {self.budget.spent_today():.6f}\n"
            f"Tokens em API externa hoje: {tok_in} de entrada + {tok_out} de saída"
            + (f" (limite diário: {limit})" if limit else "")
        ))

        out = QPlainTextEdit()
        out.setReadOnly(True)
        outer.addWidget(out, 1)

        lines = []
        for x in reversed(self.audit.load()[-500:]):
            lines.append(
                f"{x.get('timestamp')} | {x.get('task')} | {x.get('profile_name')} | "
                f"{x.get('model')} | external={x.get('external')} | "
                f"fallback={x.get('used_fallback')} | success={x.get('success')} | "
                f"{x.get('latency_s')}s | custo≈US$ {x.get('estimated_cost_usd',0):.8f}"
                + (f" | erro={x.get('error')}" if x.get("error") else "")
            )
        out.setPlainText("\n".join(lines) if lines else "Nenhuma chamada registrada.")
