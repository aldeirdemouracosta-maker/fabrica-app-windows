
from pathlib import Path
import tempfile
from app.privacy.project_policy import ProjectPrivacyStore, ProjectPrivacyPolicy

def test_project_privacy_roundtrip():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        s = ProjectPrivacyStore()
        s.save(root, ProjectPrivacyPolicy(
            allow_external_ai=False,
            confirm_each_external_call=True,
            redact_secrets=True
        ))
        got = s.load(root)
        assert got.allow_external_ai is False
        assert got.confirm_each_external_call is True
