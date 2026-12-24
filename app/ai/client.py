
from __future__ import annotations

class LocalAIClient:
    """
    Wrapper de compatibilidade para AIRouter.
    Permite task routing sem mudar toda a aplicação.
    """
    def __init__(self, router=None, *args, **kwargs):
        self.router = router

    def health(self, task: str = "chat"):
        return bool(self.router and self.router.health(task))

    def chat(self, prompt: str, task: str = "chat", schema: dict | None = None, on_token=None) -> str:
        if not self.router:
            raise RuntimeError("AIRouter não configurado.")
        return self.router.chat(prompt, task=task, schema=schema, on_token=on_token)

    def context_budget(self, task: str = "chat"):
        if not self.router:
            return 8192, 1024
        return self.router.context_budget(task)

    def discover_models(self, profile=None):
        if not self.router:
            return []
        return self.router.discover_models(profile=profile)
