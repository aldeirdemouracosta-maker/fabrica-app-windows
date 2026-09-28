
from types import SimpleNamespace
from app.ai.inventory import ModelInventory


class FakeRouter:
    def __init__(self):
        self.profile_manager = SimpleNamespace(
            list_profiles=lambda: [SimpleNamespace(provider="ollama", name="Ollama")]
        )
    def active_profile(self):
        return SimpleNamespace(provider="ollama")
    def discover_models(self, profile=None):
        return [
            SimpleNamespace(name="qwen:1b", provider="ollama", size=123, details={"x":1})
        ]


def test_inventory_maps_models():
    items = ModelInventory(FakeRouter()).ollama_models()
    assert len(items) == 1
    assert items[0].name == "qwen:1b"
    assert items[0].size_bytes == 123
