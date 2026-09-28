
from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QGridLayout, QLabel, QComboBox, QPushButton,
    QMessageBox
)

from app.ai.task_router import TASKS, TASK_LABELS, TaskRoute


class TaskRoutingDialog(QDialog):
    def __init__(self, profile_manager, routing_manager, router, parent=None):
        super().__init__(parent)
        self.pm = profile_manager
        self.rm = routing_manager
        self.router = router
        self.setWindowTitle("Roteamento de Modelos por Tarefa")
        self.resize(760, 420)

        outer = QVBoxLayout(self)
        outer.addWidget(QLabel(
            "Escolha um perfil e modelo diferente para cada tipo de tarefa. "
            "Se deixar em 'Perfil ativo', será usado o perfil principal."
        ))

        grid = QGridLayout()
        grid.addWidget(QLabel("Tarefa"), 0, 0)
        grid.addWidget(QLabel("Perfil"), 0, 1)
        grid.addWidget(QLabel("Modelo"), 0, 2)
        grid.addWidget(QLabel(""), 0, 3)

        self.rows = {}
        profiles = self.pm.list_profiles()
        profile_map = {p.id: p for p in profiles}

        for row_i, task in enumerate(TASKS, start=1):
            label = QLabel(TASK_LABELS.get(task, task))
            profile_combo = QComboBox()
            profile_combo.addItem("Perfil ativo", None)
            for p in profiles:
                profile_combo.addItem(p.name, p.id)

            model_combo = QComboBox()
            model_combo.setEditable(True)

            route = self.rm.get(task)
            if route.profile_id:
                idx = profile_combo.findData(route.profile_id)
                if idx >= 0:
                    profile_combo.setCurrentIndex(idx)
            if route.model:
                model_combo.setCurrentText(route.model)

            discover = QPushButton("Modelos")
            discover.clicked.connect(
                lambda _=False, t=task: self.discover_for_task(t)
            )

            grid.addWidget(label, row_i, 0)
            grid.addWidget(profile_combo, row_i, 1)
            grid.addWidget(model_combo, row_i, 2)
            grid.addWidget(discover, row_i, 3)

            self.rows[task] = (profile_combo, model_combo)

        outer.addLayout(grid)

        save = QPushButton("Salvar roteamento")
        save.clicked.connect(self.save_routes)
        outer.addWidget(save)

    def discover_for_task(self, task):
        profile_combo, model_combo = self.rows[task]
        profile_id = profile_combo.currentData()
        profile = self.router.profile_by_id(profile_id)

        try:
            models = self.router.discover_models(profile=profile)
        except Exception as e:
            QMessageBox.warning(self, "Modelos", f"Falha ao consultar modelos:\\n{e}")
            return

        model_combo.clear()
        for m in models:
            model_combo.addItem(m.name, m.id)

        if not models:
            QMessageBox.information(self, "Modelos", "Nenhum modelo encontrado.")

    def save_routes(self):
        for task, (profile_combo, model_combo) in self.rows.items():
            self.rm.set(TaskRoute(
                task=task,
                profile_id=profile_combo.currentData(),
                model=model_combo.currentText().strip() or None,
            ))
        QMessageBox.information(self, "Roteamento", "Roteamento salvo.")
        self.accept()
