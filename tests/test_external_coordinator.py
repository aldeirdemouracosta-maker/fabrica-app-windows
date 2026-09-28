
from app.privacy.external_coordinator import ExternalCallCoordinator
from app.privacy.confirmation import ExternalConfirmationRequired

class FakeRouter:
    def __init__(self):
        self.confirmed = False
    def chat(self, prompt, task="chat"):
        raise ExternalConfirmationRequired("Cloud", "m", task)
    def chat_confirmed_external(self, prompt, task="chat"):
        self.confirmed = True
        return "ok"

def test_coordinator_confirms():
    router = FakeRouter()
    c = ExternalCallCoordinator(router, lambda req: True)
    assert c.chat("x") == "ok"
    assert router.confirmed is True

def test_coordinator_rejects():
    router = FakeRouter()
    c = ExternalCallCoordinator(router, lambda req: False)
    try:
        c.chat("x")
    except RuntimeError:
        pass
    else:
        raise AssertionError("Deveria cancelar")
