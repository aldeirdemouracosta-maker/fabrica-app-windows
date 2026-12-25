
from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QGridLayout, QLabel, QComboBox, QDoubleSpinBox,
    QSpinBox, QCheckBox, QPushButton, QGroupBox, QFormLayout, QMessageBox
)

from app.ai.task_policy import TASKS, TaskPolicy
from app.ai.budget import BudgetConfig

TASK_LABELS = {
    "chat": "Chat geral",
    "code": "Código",
    "analysis": "Análise",
    "ui": "Interface/UI",
    "fix": "Correção",
    "light": "Tarefas leves",
}

class AIPolicyDialog(QDialog):
    def __init__(self, pm, policy_manager, budget_manager, parent=None):
        super().__init__(parent)
        self.pm = pm
        self.policies = policy_manager
        self.budget = budget_manager
        self.setWindowTitle("Políticas de IA")
        self.resize(980, 580)

        outer = QVBoxLayout(self)

        box = QGroupBox("Orçamento opcional de API")
        form = QFormLayout(box)
        cfg = self.budget.load_config()
        self.budget_enabled = QCheckBox("Ativar limite diário")
        self.budget_enabled.setChecked(cfg.enabled)
        self.max_daily = QDoubleSpinBox()
        self.max_daily.setDecimals(4)
        self.max_daily.setRange(0.0, 10000.0)
        self.max_daily.setValue(cfg.max_daily_usd)
        self.max_daily.setPrefix("US$ ")
        form.addRow("", self.budget_enabled)
        form.addRow("Máximo por dia:", self.max_daily)
        self.max_daily_tokens = QSpinBox()
        self.max_daily_tokens.setRange(0, 100_000_000)
        self.max_daily_tokens.setSingleStep(10_000)
        self.max_daily_tokens.setSpecialValueText("sem limite")
        self.max_daily_tokens.setValue(cfg.max_daily_tokens)
        self.economy = QCheckBox("Modo econômico em API externa (envia menos contexto)")
        self.economy.setChecked(cfg.economy_external)
        self.max_input_tokens = QSpinBox()
        self.max_input_tokens.setRange(1000, 1_000_000)
        self.max_input_tokens.setSingleStep(1000)
        self.max_input_tokens.setValue(cfg.max_input_tokens)
        form.addRow("Máximo de tokens por dia:", self.max_daily_tokens)
        form.addRow("", self.economy)
        form.addRow("Entrada por pedido (tokens):", self.max_input_tokens)
        outer.addWidget(box)

        grid = QGridLayout()
        headers = ["Tarefa", "Temp.", "Max tokens", "Contexto", "API externa", "Fallback", "Perfil fallback", "Modelo fallback"]
        for c, h in enumerate(headers):
            grid.addWidget(QLabel(h), 0, c)

        self.rows = {}
        profiles = self.pm.list_profiles()

        for r, task in enumerate(TASKS, start=1):
            p = self.policies.get(task)

            temp = QDoubleSpinBox()
            temp.setRange(0.0, 2.0)
            temp.setSingleStep(0.1)
            temp.setValue(p.temperature)

            max_tokens = QSpinBox()
            max_tokens.setRange(32, 131072)
            max_tokens.setValue(p.max_tokens)

            context = QSpinBox()
            context.setRange(512, 1048576)
            context.setValue(p.context_window)

            external = QCheckBox()
            external.setChecked(p.external_allowed)

            fallback = QCheckBox()
            fallback.setChecked(p.fallback_enabled)

            profile_combo = QComboBox()
            profile_combo.addItem("Nenhum", None)
            for prof in profiles:
                profile_combo.addItem(prof.name, prof.id)
            idx = profile_combo.findData(p.fallback_profile_id)
            if idx >= 0:
                profile_combo.setCurrentIndex(idx)

            model = QComboBox()
            model.setEditable(True)
            if p.fallback_model:
                model.setCurrentText(p.fallback_model)

            grid.addWidget(QLabel(TASK_LABELS.get(task, task)), r, 0)
            grid.addWidget(temp, r, 1)
            grid.addWidget(max_tokens, r, 2)
            grid.addWidget(context, r, 3)
            grid.addWidget(external, r, 4)
            grid.addWidget(fallback, r, 5)
            grid.addWidget(profile_combo, r, 6)
            grid.addWidget(model, r, 7)

            self.rows[task] = (temp, max_tokens, context, external, fallback, profile_combo, model)

        outer.addLayout(grid)

        note = QLabel(
            "Privacidade: desative 'API externa' para impedir que aquela tarefa seja enviada "
            "a perfis com chave. O log de auditoria guarda somente metadados; não armazena "
            "o conteúdo de prompts ou respostas."
        )
        note.setWordWrap(True)
        outer.addWidget(note)

        save = QPushButton("Salvar políticas")
        save.clicked.connect(self.save)
        outer.addWidget(save)

    def save(self):
        self.budget.save_config(BudgetConfig(
            enabled=self.budget_enabled.isChecked(),
            max_daily_usd=self.max_daily.value(),
            max_daily_tokens=self.max_daily_tokens.value(),
            economy_external=self.economy.isChecked(),
            max_input_tokens=self.max_input_tokens.value(),
        ))

        for task, widgets in self.rows.items():
            temp, max_tokens, context, external, fallback, profile_combo, model = widgets
            self.policies.set(TaskPolicy(
                task=task,
                temperature=temp.value(),
                max_tokens=max_tokens.value(),
                context_window=context.value(),
                external_allowed=external.isChecked(),
                fallback_enabled=fallback.isChecked(),
                fallback_profile_id=profile_combo.currentData(),
                fallback_model=model.currentText().strip() or None,
            ))

        QMessageBox.information(self, "Políticas de IA", "Políticas salvas.")
        self.accept()
