
from app.ai.model_discovery import ModelInfo

def test_model_info_dataclass():
    m = ModelInfo(id="x", name="x", provider="ollama", size=123)
    assert m.id == "x"
    assert m.size == 123
