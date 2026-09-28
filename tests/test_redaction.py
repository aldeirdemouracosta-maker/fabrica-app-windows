
from app.privacy.redaction import redact_secrets

def test_redacts_openai_style_key():
    text = "minha chave é sk-abcdefghijklmnopqrstuvwxyz123456"
    out, found = redact_secrets(text)
    assert "sk-abcdefghijklmnopqrstuvwxyz123456" not in out
    assert "[REDACTED]" in out

def test_redacts_generic_token_assignment():
    text = 'api_key="ABCDEFGHIJKL123456789"'
    out, found = redact_secrets(text)
    assert "ABCDEFGHIJKL123456789" not in out
    assert "[REDACTED]" in out
