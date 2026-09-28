
from __future__ import annotations

class ExternalConfirmationRequired(RuntimeError):
    def __init__(self, profile_name: str, model: str, task: str):
        self.profile_name = profile_name
        self.model = model
        self.task = task
        super().__init__(
            f"Confirmação necessária para usar API externa: "
            f"{profile_name} / {model} / tarefa={task}"
        )
