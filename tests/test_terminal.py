import sys
from pathlib import Path
from types import SimpleNamespace
import pytest

from app.cli import TerminalApp, main
from app.ai.endpoints import is_local_endpoint
from app.ai.profiles import AIProfile
from app.ai.external_cli import run_agent
from app.agent.proposal import ChangeProposal, FileChange


@pytest.fixture
def terminal(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    return TerminalApp(tmp_path / "home", project, input_fn=lambda _: "s")


@pytest.mark.parametrize("url,local", [
    ("http://localhost:1234/v1", True), ("http://127.0.0.1:11434", True),
    ("http://[::1]:8080/v1", True), ("https://localhost.example/v1", False),
    ("https://example.com/v1", False), ("http://192.168.1.1", False),
    ("http://localhost@evil.com", False), ("file:///tmp/model", False),
])
def test_endpoint_classification(url, local):
    assert is_local_endpoint(url) is local


def test_cli_core_without_qt(tmp_path):
    import subprocess
    code = "import app.cli,sys; assert not any(k.startswith('PySide6') for k in sys.modules)"
    result = subprocess.run([sys.executable, "-c", code], capture_output=True)
    assert result.returncode == 0, result.stderr


def test_proposal_review_apply_rollback_and_stale_guard(terminal, monkeypatch):
    source = terminal.project / "main.py"
    source.write_text("before\n", encoding="utf-8")
    proposal = ChangeProposal("Fix", [FileChange("main.py", "after\n")])
    monkeypatch.setattr(terminal.agent, "propose", lambda *a, **k: proposal)
    terminal.execute("/propor fix")
    assert source.read_text() == "before\n"
    source.write_text("changed\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="Arquivos alterados"):
        terminal.execute("/aplicar")
    source.write_text("before\n", encoding="utf-8")
    terminal.execute("/aplicar")
    assert source.read_text() == "after\n"
    terminal.execute("/rollback")
    assert source.read_text() == "before\n"


def test_rejected_proposal_does_not_write(terminal, monkeypatch):
    monkeypatch.setattr(terminal.agent, "propose", lambda *a, **k: ChangeProposal("x", [FileChange("new.py", "x")]))
    terminal.input = lambda _: "n"
    terminal.execute("/propor x")
    terminal.execute("/aplicar")
    assert not (terminal.project / "new.py").exists()
    terminal.execute("/rejeitar")
    assert terminal.pending is None


def test_offline_blocks_keyless_remote_before_network(terminal, monkeypatch):
    import app.ai.router as module
    def denied(*a, **kw):
        pytest.fail("A rede não deve ser usada")
    monkeypatch.setattr(module.requests, "get", denied)
    monkeypatch.setattr(module.requests, "post", denied)
    p = AIProfile.create("Remote without key", "openai_compatible", "https://remote.test/v1", "m", False)
    terminal.profiles.upsert(p)
    terminal.profiles.set_active(p.id)
    terminal.execute("/modo offline")
    with pytest.raises(RuntimeError, match="Offline"):
        terminal.ai.chat("private")
    assert terminal.router.health() is False
    with pytest.raises(RuntimeError, match="offline"):
        terminal.router.discover_models()
    with pytest.raises(RuntimeError, match="Offline"):
        terminal.launch_agent("codex")


def test_local_ollama_works_in_offline(terminal, monkeypatch):
    import app.ai.router as module
    calls = []
    def post(url, **kw):
        calls.append((url, kw))
        return SimpleNamespace(raise_for_status=lambda: None, json=lambda: {"response": "local response"})
    monkeypatch.setattr(module.requests, "post", post)
    ollama = next(p for p in terminal.profiles.list_profiles() if p.provider == "ollama")
    terminal.profiles.set_active(ollama.id)
    terminal.execute("/modo offline")
    assert terminal.ai.chat("hello") == "local response"
    assert calls[0][1]["json"]["options"]["num_ctx"] >= 8192      # contexto não fica no padrão de 2-4k
    assert calls[0][0].startswith("http://127.0.0.1:11434/")
    assert calls[0][1]["allow_redirects"] is False


def test_anthropic_headers_and_text_response(terminal, monkeypatch):
    from app.ai.secrets import SecretStore
    import app.ai.router as module
    monkeypatch.setattr(SecretStore, "get", lambda *a: "test-secret")
    calls = []
    def post(url, **kw):
        calls.append((url, kw))
        return SimpleNamespace(raise_for_status=lambda: None, json=lambda: {
            "content": [{"type": "thinking"}, {"type": "text", "text": "Claude response"}]})
    monkeypatch.setattr(module.requests, "post", post)
    p = AIProfile.create("Claude", "anthropic", "https://api.anthropic.com/v1", "chosen-model", True)
    terminal.profiles.upsert(p)
    terminal.profiles.set_active(p.id)
    assert terminal.ai.chat("hello") == "Claude response"
    assert calls[0][0].endswith("/v1/messages")
    headers = calls[0][1]["headers"]
    assert headers["x-api-key"] == "test-secret"
    assert "Authorization" not in headers


def test_missing_or_offline_cli_is_not_launched(tmp_path, monkeypatch):
    import app.ai.external_cli as module
    monkeypatch.setattr(module.shutil, "which", lambda _: None)
    with pytest.raises(RuntimeError, match="não instalado"):
        run_agent("aider", tmp_path)
    with pytest.raises(RuntimeError, match="offline"):
        run_agent("aider", tmp_path, offline=True)


def test_external_cli_uses_project_and_preserves_approvals(tmp_path, monkeypatch):
    import app.ai.external_cli as module
    monkeypatch.setattr(module.shutil, "which", lambda _: "aider")
    calls = []
    monkeypatch.setattr(module.subprocess, "call", lambda args, **kw: calls.append((args, kw)) or 7)
    assert run_agent("aider", tmp_path, model="ollama_chat/local", base_url="http://localhost:11434") == 7
    assert calls[0][0] == ["aider", "--model", "ollama_chat/local"]
    assert calls[0][1]["cwd"] == tmp_path.resolve()
    assert calls[0][1]["shell"] is False


def test_main_configuration_and_repl(terminal, capsys):
    home, project = terminal.home, terminal.project
    common = ["--home", str(home), "--project", str(project)]
    assert main(common + ["profile-add", "--name", "custom", "--provider", "ollama", "--url", "http://localhost:11434", "--model", "local"]) == 0
    assert main(common + ["use", "custom"]) == 0
    assert main(common + ["mode", "offline"]) == 0
    assert main(common + ["status"]) == 0
    assert "custom" in capsys.readouterr().out
    replies = iter(["/ajuda", "/invalido", "/sair"])
    terminal.input = lambda _: next(replies)
    assert terminal.loop() == 0


def test_cli_respects_project_external_block(terminal):
    from app.privacy.project_policy import ProjectPrivacyStore, ProjectPrivacyPolicy
    store = ProjectPrivacyStore()
    policy = store.load(terminal.project)
    policy.allow_external_ai = False
    store.save(terminal.project, policy)
    with pytest.raises(RuntimeError, match="projeto bloqueia"):
        terminal.launch_agent("codex")


@pytest.mark.parametrize("url,model,token_field", [
    ("https://api.openai.com/v1", "gpt-5", "max_completion_tokens"),
    ("https://generativelanguage.googleapis.com/v1beta/openai", "gemini-model", "max_tokens"),
])
def test_online_compatible_payloads(terminal, monkeypatch, url, model, token_field):
    import app.ai.router as module
    from app.ai.secrets import SecretStore
    monkeypatch.setattr(SecretStore, "get", lambda *a: "test-secret")
    calls = []
    def post(endpoint, **kw):
        calls.append((endpoint, kw))
        return SimpleNamespace(raise_for_status=lambda: None, json=lambda: {"choices": [{"message": {"content": "ok"}}]})
    monkeypatch.setattr(module.requests, "post", post)
    p = AIProfile.create("Online", "openai_compatible", url, model, True)
    terminal.profiles.upsert(p)
    terminal.profiles.set_active(p.id)
    assert terminal.ai.chat("hello") == "ok"
    assert calls[0][0] == url + "/chat/completions"
    assert token_field in calls[0][1]["json"]
    if token_field == "max_completion_tokens":
        assert "temperature" not in calls[0][1]["json"]


def test_connection_error_is_explained(monkeypatch, tmp_path, capsys):
    import requests
    import app.ai.router as module
    from app.cli import main
    def down(url, **kw):
        raise requests.exceptions.ConnectionError(
            "HTTPConnectionPool(host='127.0.0.1', port=8080): Max retries exceeded with url: /v1/models")
    monkeypatch.setattr(module.requests, "post", down)
    monkeypatch.setattr(module.requests, "get", down)
    assert main(["--home", str(tmp_path / "home"), "--project", str(tmp_path), "chat", "oi"]) == 1
    err = capsys.readouterr().err
    assert "não respondeu em 127.0.0.1:8080" in err and "llama-server" in err
    assert "HTTPConnectionPool" not in err
