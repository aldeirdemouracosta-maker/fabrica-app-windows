"""
Servidor falso compatível com OpenAI (como Ollama / llama.cpp), com respostas roteirizadas.
Serve para testar o caminho completo: HTTP, streaming SSE e chamadas de ferramenta.
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def tool_turn(name: str, args, text: str = "", delay: float = 0, prompt_tokens: int = 120) -> dict:
    """args pode ser um texto: vai cru, para simular JSON quebrado."""
    return {"text": text, "tool": (name, args), "delay": delay, "prompt_tokens": prompt_tokens}


def text_turn(text: str, delay: float = 0, prompt_tokens: int = 120) -> dict:
    return {"text": text, "tool": None, "delay": delay, "prompt_tokens": prompt_tokens}


class FakeLLM:
    def __init__(self, turns: list[dict], models=("qwen2.5-coder:7b", "llama3.1:8b")):
        self.turns = list(turns)
        self.models = list(models)
        self.requests: list[dict] = []
        handler = self._handler()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/v1"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()

    def _handler(self):
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                if self.path.endswith("/models"):
                    body = json.dumps({"data": [{"id": m} for m in fake.models]}).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                else:
                    self.send_response(404)
                    self.end_headers()

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                fake.requests.append(body)
                turn = fake.turns.pop(0) if fake.turns else text_turn("(sem mais respostas)")
                if turn.get("delay"):
                    import time
                    time.sleep(turn["delay"])   # simula o modelo pensando
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()

                def send(obj):
                    # acentos sem escape e sem charset no cabeçalho, exatamente como o Ollama
                    self.wfile.write(f"data: {json.dumps(obj, ensure_ascii=False)}\n\n".encode("utf-8"))
                    self.wfile.flush()

                for word in turn["text"].split(" ") if turn["text"] else []:
                    send({"choices": [{"index": 0, "delta": {"content": word + " "}}]})
                if turn["tool"]:
                    name, args = turn["tool"]
                    send({"choices": [{"index": 0, "delta": {"tool_calls": [{
                        "index": 0, "id": f"call_{len(fake.requests)}", "type": "function",
                        "function": {"name": name,
                                     "arguments": args if isinstance(args, str) else json.dumps(args)}}]}}]})
                    finish = "tool_calls"
                else:
                    finish = "stop"
                send({"choices": [{"index": 0, "delta": {}, "finish_reason": finish}],
                      "usage": {"prompt_tokens": turn.get("prompt_tokens", 120), "completion_tokens": 30}})
                self.wfile.write(b"data: [DONE]\n\n")

        return Handler
