"""Streaming: respostas aos pedaços (llama.cpp/OpenAI via SSE e Ollama) e cancelamento real."""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app.ai.profiles import AIProfile, ProfileManager
from app.ai.router import AIRouter, GenerationCancelled
from app.ai.task_policy import TaskPolicyManager

# Inclui separadores Unicode (U+2028, U+0085) que o llama.cpp envia sem escapar.
WORDS = ["Olá", ", ", "eu\u2028", "sou ", "o\x85", "Fábrica", "."]


class StreamServer:
    def __init__(self, delay=0.02, count=len(WORDS)):
        self.sent = 0
        self.disconnected = threading.Event()
        fake = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def do_GET(self):
                body = b'{"data":[{"id":"m"}]}' if self.path.endswith("/models") else b"{}"
                self.send_response(200 if self.path.endswith("/models") else 404)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                ollama = self.path.endswith("/api/generate")
                self.send_response(200)
                self.send_header("Content-Type", "application/x-ndjson" if ollama else "text/event-stream")
                self.send_header("Connection", "close")
                self.end_headers()
                assert payload["stream"] is True
                try:
                    for i, w in enumerate(WORDS * 20):
                        if ollama:
                            line = json.dumps({"response": w, "done": False}, ensure_ascii=False) + "\n"
                        else:
                            line = "data: " + json.dumps({"choices": [{"delta": {"content": w}}]},
                                                         ensure_ascii=False) + "\n\n"
                        self.wfile.write(line.encode())
                        self.wfile.flush()
                        fake.sent = i + 1
                        time.sleep(delay)
                        if i + 1 == count:
                            break
                    end = json.dumps({"response": "", "done": True}) + "\n" if ollama else "data: [DONE]\n\n"
                    self.wfile.write(end.encode())
                except ConnectionError:  # no Windows é ConnectionAbortedError
                    fake.disconnected.set()

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


@pytest.fixture
def server():
    s = StreamServer()
    yield s
    s.close()


def router_for(tmp_path, provider, url):
    pm = ProfileManager(tmp_path / "p.json")
    profile = AIProfile.create("x", provider, url, "m")
    pm.upsert(profile)
    pm.set_active(profile.id)
    return AIRouter(pm, None, TaskPolicyManager(tmp_path / "pol.json"))


@pytest.mark.parametrize("provider,suffix", [("openai_compatible", "/v1"), ("ollama", "")])
def test_streaming_delivers_pieces_in_order(tmp_path, server, provider, suffix):
    router = router_for(tmp_path, provider, f"http://127.0.0.1:{server.port}{suffix}")
    pieces = []
    text = router.chat("oi", on_token=pieces.append)
    assert pieces == WORDS
    assert text == "".join(WORDS)


def test_on_token_false_stops_generation(tmp_path):
    slow = StreamServer(delay=0.02, count=len(WORDS) * 20)
    try:
        router = router_for(tmp_path, "openai_compatible", f"http://127.0.0.1:{slow.port}/v1")
        got = []

        def on_token(piece):
            got.append(piece)
            return len(got) < 2  # cancela no segundo pedaço

        with pytest.raises(GenerationCancelled):
            router.chat("oi", on_token=on_token)
        assert got == WORDS[:2]
        assert slow.disconnected.wait(3)  # o servidor percebeu a conexão fechada
        assert slow.sent < len(WORDS) * 20  # e parou antes de terminar
    finally:
        slow.close()


def test_without_on_token_request_is_not_streamed(tmp_path, monkeypatch):
    import app.ai.router as router_mod
    sent = {}

    class Resp:
        status_code = 200

        def raise_for_status(self):
            pass

        def json(self):
            return {"choices": [{"message": {"content": "inteiro"}}]}

    def fake_post(url, json=None, stream=False, **kw):
        sent.update(json, http_stream=stream)
        return Resp()

    monkeypatch.setattr(router_mod.requests, "post", fake_post)
    router = router_for(tmp_path, "openai_compatible", "http://127.0.0.1:9/v1")
    monkeypatch.setattr(router, "_resolve_model", lambda p, m: m)
    assert router.chat("oi") == "inteiro"
    assert sent["stream"] is False and sent["http_stream"] is False


def test_server_that_ignores_stream_still_works(tmp_path, monkeypatch):
    import app.ai.router as router_mod

    class Resp:
        status_code = 200
        encoding = None

        def raise_for_status(self):
            pass

        def iter_lines(self, decode_unicode=False, delimiter=None):
            yield b'{"choices": [{"message":'
            yield b'  {"content": "resposta inteira"}}]}'

        def close(self):
            pass

    monkeypatch.setattr(router_mod.requests, "post", lambda *a, **k: Resp())
    router = router_for(tmp_path, "openai_compatible", "http://127.0.0.1:9/v1")
    monkeypatch.setattr(router, "_resolve_model", lambda p, m: m)
    pieces = []
    assert router.chat("oi", on_token=pieces.append) == "resposta inteira"
    assert pieces == ["resposta inteira"]
