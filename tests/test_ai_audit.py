
from pathlib import Path
import tempfile, json
from app.audit.ai_audit import AIAuditLogger, AIAuditRecord

def test_audit_does_not_need_prompt_content():
    with tempfile.TemporaryDirectory() as td:
        p = Path(td)/"audit.json"
        a = AIAuditLogger(p)
        a.append(AIAuditRecord(
            timestamp="2026-01-01T00:00:00",
            task="code",
            provider="ollama",
            profile_name="local",
            model="x",
            external=False,
            success=True,
            latency_s=1.0,
            prompt_chars=123,
            response_chars=456,
        ))
        raw = p.read_text(encoding="utf-8")
        assert "prompt_chars" in raw
        assert '"prompt":' not in raw
        assert '"response":' not in raw
