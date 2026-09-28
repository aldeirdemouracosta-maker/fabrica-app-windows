
from __future__ import annotations
from dataclasses import dataclass

@dataclass
class ExternalCallDecision:
    allowed: bool
    requires_confirmation: bool
    reason: str

def decide_external_call(global_mode, task_policy, project_policy=None):
    if global_mode.mode == "offline":
        return ExternalCallDecision(False, False, "Modo global 100% Offline.")

    if task_policy is not None and not task_policy.external_allowed:
        return ExternalCallDecision(False, False, "A tarefa não permite API externa.")

    if project_policy is not None and not project_policy.allow_external_ai:
        return ExternalCallDecision(False, False, "O projeto bloqueia IA externa.")

    require_confirm = bool(global_mode.confirm_external_calls)
    if project_policy is not None and project_policy.confirm_each_external_call:
        require_confirm = True

    return ExternalCallDecision(True, require_confirm, "Chamada externa permitida.")
