
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class ExternalRequest:
    profile_name: str
    model: str
    task: str
    external: bool


class ExternalCallCoordinator:
    """
    Camada de integração para a UI.
    Garante que qualquer fluxo possa tratar confirmação externa da mesma forma.
    """

    def __init__(self, router, confirm_callback):
        self.router = router
        self.confirm_callback = confirm_callback

    def chat(self, prompt: str, task: str = "chat", schema: dict | None = None, on_token=None):
        from app.privacy.confirmation import ExternalConfirmationRequired

        extra = {k: v for k, v in (("schema", schema), ("on_token", on_token)) if v is not None}
        try:
            return self.router.chat(prompt, task=task, **extra)
        except ExternalConfirmationRequired as exc:
            approved = self.confirm_callback(
                ExternalRequest(
                    profile_name=exc.profile_name,
                    model=exc.model,
                    task=exc.task,
                    external=True,
                )
            )
            if not approved:
                raise RuntimeError("Chamada externa cancelada pelo usuário.")
            return self.router.chat_confirmed_external(prompt, task=task, **extra)
