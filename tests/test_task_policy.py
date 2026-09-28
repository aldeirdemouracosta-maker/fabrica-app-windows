
from pathlib import Path
import tempfile
from app.ai.task_policy import TaskPolicyManager, TaskPolicy

def test_policy_roundtrip():
    with tempfile.TemporaryDirectory() as td:
        m = TaskPolicyManager(Path(td)/"p.json")
        p = TaskPolicy(
            task="code",
            temperature=0.1,
            max_tokens=2048,
            context_window=32768,
            external_allowed=False,
            fallback_enabled=True,
            fallback_profile_id="x",
            fallback_model="m",
        )
        m.set(p)
        got = m.get("code")
        assert got.temperature == 0.1
        assert got.max_tokens == 2048
        assert got.external_allowed is False
        assert got.fallback_profile_id == "x"
