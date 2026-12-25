from pathlib import Path

from app.gates.runner import GateRunner
from app.gates.secret_scan import scan_project, scan_text

FAKE_OPENAI = "sk-" + "abcdefghijklmnopqrstuvwxyz123456"
FAKE_AWS = "AKIA" + "ABCDEFGHIJKLMNOP"
FAKE_GH = "ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"


def kinds(text, bare=False):
    return [f.kind for f in scan_text(text, "x.py", bare)]


def test_detects_prefixed_tokens():
    assert kinds(f"KEY = '{FAKE_OPENAI}'") == ["OPENAI_KEY"]
    assert kinds(f"aws = '{FAKE_AWS}'") == ["AWS_ACCESS_KEY"]
    assert kinds(f"t = '{FAKE_GH}'") == ["GITHUB_TOKEN"]
    assert kinds("-----BEGIN RSA PRIVATE KEY-----") == ["PRIVATE_KEY"]  # fabrica:allow-secret


def test_detects_literal_in_sensitive_field():
    assert kinds('api_key = "a1b2c3d4e5f6g7h8i9"') == ["VALOR_LITERAL_EM_CAMPO_SENSIVEL"]  # fabrica:allow-secret
    assert kinds("config = {'client_secret': 'Zx9Qw8Er7Ty6Ui5Op4'}") == ["VALOR_LITERAL_EM_CAMPO_SENSIVEL"]  # fabrica:allow-secret


def test_ignores_placeholders_env_lookups_and_plain_code():
    for line in ['api_key = "your_api_key_here"', 'token = os.environ["TOKEN_ABC123"]', 'password = "changeme123456"',
                 'secret = "<seu-segredo-aqui>"', 'token = "${TOKEN_VALUE_123}"', 'api_key = "aaaaaaaaaaaaaaaa"',
                 "def get_token(user): return user.token", 'url = "https://example.com/a1b2c3d4e5f6"',
                 'tokens = ["a", "b"]', 'password = "short1"']:
        assert kinds(line) == [], line


def test_bare_values_only_in_config_files():
    line = "API_KEY=a1b2c3d4e5f6g7h8i9"
    assert kinds(line, bare=False) == []
    assert kinds(line, bare=True) == ["VALOR_EM_ARQUIVO_DE_CONFIGURACAO"]


def test_allow_marker_silences_line():
    assert kinds(f"KEY = '{FAKE_OPENAI}'  # fabrica:allow-secret") == []


def test_scan_project_reports_location_never_the_value(tmp_path):
    (tmp_path / "ok.py").write_text("print(1)\n", encoding="utf-8")
    (tmp_path / "config.py").write_text(f"\nKEY = '{FAKE_OPENAI}'\n", encoding="utf-8")
    (tmp_path / ".env").write_text("DB_PASSWORD=Zx9Qw8Er7Ty6Ui5Op4\n", encoding="utf-8")
    (tmp_path / ".env.example").write_text("DB_PASSWORD=Zx9Qw8Er7Ty6Ui5Op4\n", encoding="utf-8")
    (tmp_path / "blob.bin").write_bytes(b"\0" + FAKE_OPENAI.encode())
    found = {(f.path, f.line) for f in scan_project(tmp_path)}
    assert found == {("config.py", 2), (".env", 1)}

    result = GateRunner().run_gate(tmp_path, "security_check")
    assert result.status == "FAIL"
    assert "config.py:2" in result.output and FAKE_OPENAI not in result.output and "Zx9Qw8Er7Ty6Ui5Op4" not in result.output


def test_security_gate_still_passes_clean_project(tmp_path):
    (tmp_path / "a.py").write_text("x = 1\ntoken_count = 10\n", encoding="utf-8")
    assert GateRunner().run_gate(tmp_path, "security_check").status == "PASS"
