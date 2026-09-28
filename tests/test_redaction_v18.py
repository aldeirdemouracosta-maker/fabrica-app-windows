
from app.privacy.redaction import redact_secrets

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
