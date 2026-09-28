"""
Modelo local (Ollama, LM Studio, llama.cpp) pela API compatível com OpenAI.
Roda 100% no computador: nada sai da máquina e não há custo por uso.
O modelo precisa suportar chamadas de ferramenta (ex.: qwen3-coder, llama3.1+).
"""

from __future__ import annotations

import json
from typing import Callable

import requests

from fabrica.agent.tools import TOOL_SPECS
from fabrica.providers.base import Provider, ProviderError, ToolCall, Turn

_STOP = {"stop": "end", "tool_calls": "tool_use", "length": "max_tokens",
         "content_filter": "refusal", "function_call": "tool_use"}


def _tools():
    return [{"type": "function", "function": {
        "name": s["name"], "description": s["description"], "parameters": s["schema"],
    }} for s in TOOL_SPECS]


def list_models(base_url: str, timeout: float = 5) -> list[str]:
    r = requests.get(f"{base_url.rstrip('/')}/models", timeout=timeout)
    r.raise_for_status()
    return sorted(m["id"] for m in r.json().get("data", []) if "id" in m)


class LocalProvider(Provider):
    is_cloud = False

    def __init__(self, base_url: str, model: str, system_prompt: str, session=None):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.name = f"Local ({model})"
        self.http = session or requests.Session()
        self.messages: list = [{"role": "system", "content": system_prompt}]

    def add_user(self, text: str):
        self.messages.append({"role": "user", "content": text})

    def run_turn(self, on_text: Callable[[str], None], should_stop: Callable[[], bool]) -> Turn:
        payload = {
            "model": self.model,
            "messages": self.messages,
            "tools": _tools(),
            "stream": True,
            "stream_options": {"include_usage": True},
            "temperature": 0.2,
        }
        try:
            resp = self.http.post(f"{self.base_url}/chat/completions", json=payload,
                                  stream=True, timeout=(10, 600))
        except requests.RequestException as e:
            raise ProviderError(
                f"Não consegui falar com o modelo local em {self.base_url}. "
                "Confira se o Ollama/LM Studio está aberto."
            ) from e
        if resp.status_code >= 400:
            detail = resp.text[:300]
            if "tool" in detail.lower():
                raise ProviderError(
                    f"O modelo local '{self.model}' não aceita ferramentas. "
                    "Use um modelo com suporte (ex.: qwen3-coder, llama3.1)."
                )
            raise ProviderError(f"Modelo local respondeu erro {resp.status_code}: {detail}")

        text_parts: list[str] = []
        calls: dict[int, dict] = {}
        finish = "stop"
        usage = {}
        with resp:
            for raw in resp.iter_lines(decode_unicode=True):
                if should_stop():
                    return Turn(stop="cancelled")
                if not raw or not raw.startswith("data:"):
                    continue
                data = raw[5:].strip()
                if data == "[DONE]":
                    break
                try:
                    chunk = json.loads(data)
                except ValueError:
                    continue
                usage = chunk.get("usage") or usage
                for choice in chunk.get("choices", []):
                    delta = choice.get("delta") or {}
                    if delta.get("content"):
                        text_parts.append(delta["content"])
                        on_text(delta["content"])
                    for tc in delta.get("tool_calls") or []:
                        slot = calls.setdefault(tc.get("index", len(calls)),
                                                {"id": "", "name": "", "arguments": ""})
                        slot["id"] = tc.get("id") or slot["id"]
                        fn = tc.get("function") or {}
                        slot["name"] = fn.get("name") or slot["name"]
                        slot["arguments"] += fn.get("arguments") or ""
                    if choice.get("finish_reason"):
                        finish = choice["finish_reason"]

        tool_calls = []
        for i, slot in sorted(calls.items()):
            try:
                args = json.loads(slot["arguments"] or "{}")
            except ValueError:
                args = None  # inválido: o agente devolve erro ao modelo
            tool_calls.append(ToolCall(slot["id"] or f"call_{i}", slot["name"], args))

        text = "".join(text_parts)
        assistant = {"role": "assistant", "content": text or None}
        if tool_calls:
            assistant["tool_calls"] = [{
                "id": c.id, "type": "function",
                "function": {"name": c.name, "arguments": calls[i]["arguments"] or "{}"},
            } for i, c in zip(sorted(calls), tool_calls)]
        self.messages.append(assistant)

        stop = _STOP.get(finish, "end")
        if tool_calls and stop == "end":
            stop = "tool_use"  # alguns servidores informam "stop" mesmo com ferramentas
        return Turn(text=text, tool_calls=tool_calls, stop=stop,
                    input_tokens=usage.get("prompt_tokens", 0) or 0,
                    output_tokens=usage.get("completion_tokens", 0) or 0)

    def add_tool_results(self, results):
        for tid, out, err in results:
            self.messages.append({"role": "tool", "tool_call_id": tid,
                                  "content": ("ERRO: " + out) if err else out})

    def history_len(self) -> int:
        return len(self.messages)

    def truncate_history(self, length: int):
        del self.messages[max(1, length):]
