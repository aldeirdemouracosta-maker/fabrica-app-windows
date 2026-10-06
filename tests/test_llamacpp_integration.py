"""Integração com servidores compatíveis com OpenAI (llama.cpp) usando um servidor falso."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from app.agent.proposal import parse_proposal, ProposalError
from app.agent.service import EngineeringAgent
from app.ai.client import LocalAIClient
from app.ai.profiles import AIProfile, ProfileManager
from app.ai.router import AIRouter
from app.ai.task_policy import TaskPolicyManager


class FakeServer:
    """Imita o llama-server: /v1/models, /props e /v1/chat/completions."""

    def __init__(self, n_ctx=4096, reject_schema=False, replies=None):
        self.n_ctx = n_ctx
        self.reject_schema = reject_schema
        self.replies = list(replies or ["ok"])
        self.requests = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, data):
                body = json.dumps(data).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if self.path == "/v1/models":
                    self._send(200, {"data": [{"id": "qwen2.5-coder-7b-q4_k_m.gguf"}]})
                elif self.path == "/props" and fake.n_ctx:
                    self._send(200, {"default_generation_settings": {"n_ctx": fake.n_ctx}})
                else:
                    self._send(404, {"error": "not found"})

            def do_POST(self):
                payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                fake.requests.append(payload)
                if fake.reject_schema and "response_format" in payload:
                    self._send(400, {"error": "response_format not supported"})
                    return
                text = fake.replies.pop(0) if len(fake.replies) > 1 else fake.replies[0]
                self._send(200, {"choices": [{"message": {"content": text}}]})

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}/v1"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


@pytest.fixture
def make_router(tmp_path):
    servers = []

    def factory(**kw):
        server = FakeServer(**kw)
        servers.append(server)
        pm = ProfileManager(tmp_path / f"profiles{len(servers)}.json")
        profile = AIProfile.create("llama.cpp teste", "openai_compatible", server.url, "auto")
        pm.upsert(profile)
        pm.set_active(profile.id)
        router = AIRouter(pm, None, TaskPolicyManager(tmp_path / f"pol{len(servers)}.json"))
        return router, server

    yield factory
    for s in servers:
        s.close()


def test_default_profiles_have_llamacpp_first_with_auto_model(tmp_path):
    pm = ProfileManager(tmp_path / "p.json")
    pm.ensure_defaults()
    active = pm.get_active()
    assert active.base_url == "http://127.0.0.1:8080/v1"
    assert active.model == "auto"
    names = [p.name for p in pm.list_profiles()]
    for expected in ("KoboldCpp", "Jan", "llamafile", "LocalAI", "MLC LLM", "mistral.rs", "Ollama"):
        assert expected in names


def test_auto_model_and_server_context_are_used(make_router):
    router, server = make_router(n_ctx=4096)
    assert router.chat("olá", task="fix") == "ok"
    sent = server.requests[-1]
    assert sent["model"] == "qwen2.5-coder-7b-q4_k_m.gguf"
    # Política de "fix" pede 4096 tokens, mas a resposta é limitada a metade do contexto.
    assert sent["max_tokens"] == 2048
    assert router.context_budget("fix") == (4096, 2048)


def test_schema_is_sent_as_response_format(make_router):
    router, server = make_router()
    router.chat("x", task="fix", schema={"type": "object"})
    rf = server.requests[-1]["response_format"]
    assert rf["type"] == "json_schema"
    assert rf["json_schema"]["schema"] == {"type": "object"}


def test_server_without_schema_support_falls_back(make_router):
    router, server = make_router(reject_schema=True)
    assert router.chat("x", task="fix", schema={"type": "object"}) == "ok"
    assert "response_format" not in server.requests[-1]
    # Lembra que o servidor não suporta e não tenta de novo.
    router.chat("y", task="fix", schema={"type": "object"})
    assert "response_format" not in server.requests[-1]


def test_unknown_context_uses_policy_window(make_router):
    router, _server = make_router(n_ctx=None)
    assert router.context_budget("chat") == (8192, 1024)


def test_agent_retries_once_on_invalid_json_and_limits_context(make_router, tmp_path):
    valid = json.dumps({"summary": "s", "changes": [
        {"path": "a.py", "reason": "r", "content": "print(2)\n"}]})
    router, server = make_router(n_ctx=4096, replies=["isso não é json", valid])
    project = tmp_path / "proj"
    project.mkdir()
    (project / "a.py").write_text("print(1)\n")
    (project / "big.py").write_text("x = 1\n" * 20000)

    agent = EngineeringAgent(LocalAIClient(router))
    proposal = agent.propose(project, "corrija a.py")
    assert proposal.changes[0].content == "print(2)\n"
    assert len(server.requests) == 2
    assert "ATENÇÃO" in server.requests[1]["messages"][0]["content"]
    # O prompt cabe na janela de 4096 tokens (~3 caracteres/token).
    assert len(server.requests[0]["messages"][0]["content"]) < 4096 * 3
    assert "Contexto limitado" in agent.last_context_note


def test_parse_proposal_tolerates_think_block_and_surrounding_text():
    raw = ('<think>vou pensar</think>Claro! Aqui está: {"summary": "s", "changes": '
           '[{"path": "a.py", "reason": "r", "content": "x"}]} Espero ter ajudado.')
    assert parse_proposal(raw).changes[0].path == "a.py"
    with pytest.raises(ProposalError):
        parse_proposal("sem json nenhum")


def test_ollama_receives_num_ctx_and_format(tmp_path, monkeypatch):
    import app.ai.router as router_mod

    sent = {}

    class Resp:
        ok = True
        status_code = 200

        def raise_for_status(self):
            pass

        def json(self):
            return {"response": "ok"}

    def fake_post(url, json=None, **kw):
        sent.update(json)
        return Resp()

    monkeypatch.setattr(router_mod.requests, "post", fake_post)
    pm = ProfileManager(tmp_path / "p.json")
    profile = AIProfile.create("Ollama", "ollama", "http://127.0.0.1:11434", "qwen2.5-coder:7b")
    pm.upsert(profile)
    pm.set_active(profile.id)
    router = AIRouter(pm, None, TaskPolicyManager(tmp_path / "pol.json"))
    router.chat("x", task="fix", schema={"type": "object"})
    assert sent["options"]["num_ctx"] == 8192
    assert sent["options"]["num_predict"] == 4096
    assert sent["format"] == {"type": "object"}


def test_context_not_cached_while_server_is_down(tmp_path):
    pm = ProfileManager(tmp_path / "p.json")
    server = FakeServer(n_ctx=4096)
    url = server.url
    server.close()  # servidor ainda "desligado"
    profile = AIProfile.create("llama.cpp", "openai_compatible", url, "auto")
    pm.upsert(profile)
    pm.set_active(profile.id)
    router = AIRouter(pm, None, TaskPolicyManager(tmp_path / "pol.json"))
    assert router.server_context_tokens(profile) is None
    assert url not in router._server_ctx


def test_old_ollama_without_schema_support_falls_back(tmp_path, monkeypatch):
    import app.ai.router as router_mod
    sent = []

    class Resp:
        def __init__(self, code):
            self.status_code = code
            self.ok = code == 200

        def raise_for_status(self):
            if not self.ok:
                raise RuntimeError(self.status_code)

        def json(self):
            return {"response": "ok"}

    def fake_post(url, json=None, **kw):
        sent.append(dict(json))
        return Resp(400 if "format" in json else 200)

    monkeypatch.setattr(router_mod.requests, "post", fake_post)
    pm = ProfileManager(tmp_path / "p.json")
    profile = AIProfile.create("Ollama", "ollama", "http://127.0.0.1:11434", "m")
    pm.upsert(profile)
    pm.set_active(profile.id)
    router = AIRouter(pm, None, TaskPolicyManager(tmp_path / "pol.json"))
    assert router.chat("x", task="fix", schema={"type": "object"}) == "ok"
    assert "format" in sent[0] and "format" not in sent[1]
