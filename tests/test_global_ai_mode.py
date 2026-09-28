
from pathlib import Path
import tempfile
from app.privacy.global_mode import GlobalAIModeManager, GlobalAIMode

def test_global_mode_roundtrip():
    with tempfile.TemporaryDirectory() as td:
        m = GlobalAIModeManager(Path(td)/"mode.json")
        assert m.load().mode == "hybrid"
        m.save(GlobalAIMode(mode="offline", confirm_external_calls=False, redact_secrets=True))
        got = m.load()
        assert got.mode == "offline"
        assert got.confirm_external_calls is False
