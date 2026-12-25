from app.privacy.redaction import redact_secrets

def test_redacts_openai_style_key():
    text = "minha chave é sk-abcdefghijklmnopqrstuvwxyz123456"  # fabrica:allow-secret
    out, found = redact_secrets(text)
    assert "sk-abcdefghijklmnopqrstuvwxyz123456" not in out  # fabrica:allow-secret
    assert "[REDACTED]" in out

def test_redacts_generic_token_assignment():
    text = 'api_key="ABCDEFGHIJKL123456789"'  # fabrica:allow-secret
    out, found = redact_secrets(text)
    assert "ABCDEFGHIJKL123456789" not in out
    assert "[REDACTED]" in out


def test_redacts_github_token():
    token = "ghp_" + "A"*24
    out, found = redact_secrets(token)
    assert token not in out
    assert "GITHUB_TOKEN" in found

def test_redacts_google_api_key():
    token = "AIza" + "A"*35
    out, found = redact_secrets(token)
    assert token not in out
    assert "GOOGLE_API_KEY" in found
