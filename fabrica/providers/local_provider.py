"""
Modelos pela API compatível com OpenAI:
- locais (Ollama, LM Studio, llama.cpp): nada sai do computador e não há custo por uso;
- na nuvem com chave (Google Gemini, OpenAI, OpenRouter, Groq...).
O modelo precisa suportar chamadas de ferramenta.
"""

from __future__ import annotations

import json
import re
import time
from typing import Callable

import requests

from fabrica.agent.tools import TOOL_SPECS, repair_json, tool_name
from fabrica.providers.base import Provider, ProviderError, ToolCall, Turn

_STOP = {"stop": "end", "tool_calls": "tool_use", "length": "max_tokens",
         "content_filter": "refusal", "function_call": "tool_use"}


def _tools():
    return [{"type": "function", "function": {
        "name": s["name"], "description": s["description"], "parameters": s["schema"],
    }} for s in TOOL_SPECS]


# Serviços na nuvem com API compatível com OpenAI (endereço base).
CLOUD_PRESETS = {
    "Google Gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
    "OpenAI": "https://api.openai.com/v1",
    "OpenRouter": "https://openrouter.ai/api/v1",
    "Groq": "https://api.groq.com/openai/v1",
}
LOCAL_SERVERS = {
    "Ollama": "http://127.0.0.1:11434/v1",
    "LM Studio": "http://127.0.0.1:1234/v1",
    "llama.cpp (llama-server)": "http://127.0.0.1:8080/v1",
}
LLAMA_CPP_HINT = ("llama.cpp: rode  llama-server -m modelo.gguf --jinja -ngl 99 --port 8080  "
                  "(o --jinja liga as ferramentas; baixe o build Vulkan para placas AMD/Intel, CUDA para NVIDIA).")


def local_server_name(base_url: str) -> str:
    """Nome amigável do servidor local pelo endereço (porta padrão de cada um)."""
    url = (base_url or "").rstrip("/")
    for name, preset in LOCAL_SERVERS.items():
        if url == preset or url.split("://")[-1].split("/")[0].endswith(":" + preset.rsplit(":", 1)[-1].split("/")[0]):
            return name.split(" (")[0]
    return "servidor local"


KEY_LINKS = {
    "Google Gemini": "https://aistudio.google.com/apikey",
    "OpenAI": "https://platform.openai.com/api-keys",
    "OpenRouter": "https://openrouter.ai/keys",
    "Groq": "https://console.groq.com/keys",
}


def _short(detail: str) -> str:
    try:
        data = json.loads(detail)
        if isinstance(data, list):
            data = data[0]
        return str(data.get("error", {}).get("message") or detail)[:200]
    except (ValueError, AttributeError, IndexError):
        return detail[:200]


def _headers(api_key: str | None) -> dict:
    return {"Authorization": f"Bearer {api_key}"} if api_key else {}


GEMINI_HOST = "generativelanguage.googleapis.com"
_NOT_FOR_AGENT = ("embedding", "tts", "audio", "live", "image", "imagen", "veo", "aqa", "robotics")


def _gemini_models(api_key: str, timeout: float) -> list[str]:
    """Lista nativa do Gemini: só modelos de conversa (generateContent) úteis para o agente."""
    ids, token = [], None
    for _ in range(10):
        params = {"pageSize": 200, **({"pageToken": token} if token else {})}
        r = requests.get(f"https://{GEMINI_HOST}/v1beta/models", params=params,
                         headers={"x-goog-api-key": api_key}, timeout=timeout)
        r.raise_for_status()
        data = r.json()
        for m in data.get("models", []):
            name = m.get("name", "").removeprefix("models/")
            methods = m.get("supportedGenerationMethods", [])
            if name and "generateContent" in methods and not any(w in name for w in _NOT_FOR_AGENT):
                ids.append(name)
        token = data.get("nextPageToken")
        if not token:
            break
    return sorted(set(ids), reverse=True)  # versões mais novas primeiro


def list_models(base_url: str, timeout: float = 5, api_key: str | None = None) -> list[str]:
    if api_key and GEMINI_HOST in base_url:
        try:
            return _gemini_models(api_key, timeout)
        except requests.RequestException:
            pass  # tenta a lista compatível com OpenAI abaixo
    r = requests.get(f"{base_url.rstrip('/')}/models", headers=_headers(api_key), timeout=timeout)
    r.raise_for_status()
    ids = []
    for m in r.json().get("data", []):
        mid = m.get("id") if isinstance(m, dict) else None
        if mid:
            ids.append(mid.removeprefix("models/"))  # o Gemini devolve "models/gemini-..."
    return sorted(set(ids))


def ollama_loaded(base_url: str, timeout: float = 2) -> list[dict]:
    """Modelos carregados no Ollama agora, com quanto está na placa de vídeo (vazio se não for Ollama)."""
    root = base_url.rstrip("/").removesuffix("/v1")
    try:
        r = requests.get(f"{root}/api/ps", timeout=timeout)
        r.raise_for_status()
        return [{"name": m.get("name", "?"), "size": m.get("size", 0) or 0, "size_vram": m.get("size_vram", 0) or 0}
                for m in r.json().get("models", [])]
    except (requests.RequestException, ValueError):
        return []


def describe_load(m: dict) -> str:
    size = m["size"] or 1
    gpu = round(100 * m["size_vram"] / size)
    gb = m["size"] / 1024 ** 3
    if gpu >= 95:
        where = "100% na placa de vídeo (rápido)"
    elif gpu <= 5:
        where = "100% no processador (lento; o PC inteiro pode ficar pesado)"
    else:
        where = f"{gpu}% na placa de vídeo e {100 - gpu}% no processador (mais lento)"
    return f"{gb:.1f} GB, {where}"


_THOUGHT_TAGS = re.compile(r"</?(thought|think|thinking)>", re.I)
MAX_RATE_RETRIES = 4
KEEP_FULL_TOOL_RESULTS = 6   # saídas de ferramenta mais recentes enviadas completas
COMPACT_TO = 600
RETRY_STATUS = {429, 500, 502, 503, 504}


def _retry_delay(resp) -> float:
    """Quanto esperar num 429: Retry-After ou o 'retryDelay' que o Gemini informa."""
    try:
        return max(2.0, min(90.0, float(resp.headers.get("Retry-After"))))
    except (TypeError, ValueError):
        pass
    m = re.search(r'"retryDelay"\s*:\s*"(\d+(?:\.\d+)?)s"', resp.text or "")
    return max(2.0, min(90.0, float(m.group(1)))) if m else 30.0


def _tool_calls_from_text(text: str) -> list[tuple[str, dict]]:
    """Recupera chamadas escritas como JSON no texto: {"name": ..., "arguments": {...}}."""
    body = text.strip()
    tagged = re.findall(r"<tool_call>\s*(.+?)\s*(?:</tool_call>|$)", body, re.S)
    if tagged:  # formato nativo do Qwen, quando o servidor não converte
        body = "\n".join(t.strip() for t in tagged)
    fence = re.search(r"```(?:json)?\s*(.+?)```", body, re.S)
    if fence:
        body = fence.group(1).strip()
    if not body.startswith(("{", "[")):
        return []
    data = repair_json(body)
    if data is None:
        # Vários objetos seguidos, um por linha.
        data = []
        for line in body.splitlines():
            line = line.strip().rstrip(",")
            if line.startswith("{"):
                item = repair_json(line)
                if item is None:
                    return []
                data.append(item)
    items = data if isinstance(data, list) else [data]
    out = []
    for item in items:
        if not isinstance(item, dict):
            return []
        fn = item.get("function") if isinstance(item.get("function"), dict) else item
        name = tool_name(fn.get("name") or fn.get("tool"))
        args = fn.get("arguments", fn.get("parameters", fn.get("args", fn.get("input", {}))))
        if isinstance(args, str):
            args = repair_json(args)
        if name is None or not isinstance(args, dict):
            return []
        out.append((name, args))
    return out


def _daily_quota(body: str) -> bool:
    """O Gemini informa qual cota estourou; 'PerDay' é a diária, que só volta no dia seguinte."""
    return bool(re.search(r"per\s*day|perday|daily", body, re.I))


class LocalProvider(Provider):
    is_cloud = False

    def __init__(self, base_url: str, model: str, system_prompt: str, session=None,
                 api_key: str | None = None, label: str = "Local"):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.name = f"{label} ({model})"
        self.label = label
        self.is_cloud = bool(api_key)
        self.http = session or requests.Session()
        if api_key:
            self.http.headers.update(_headers(api_key))
        self._stream_options = True
        self.notify: Callable[[str], None] = lambda msg: None
        self.sleep = time.sleep
        self.messages: list = [{"role": "system", "content": system_prompt}]

    def add_user(self, text: str, images: list[dict] | None = None):
        if not images:
            self.messages.append({"role": "user", "content": text})
            return
        parts = [{"type": "text", "text": text}] + [
            {"type": "image_url", "image_url": {"url": f"data:{img['media_type']};base64,{img['data']}"}}
            for img in images]
        self.messages.append({"role": "user", "content": parts})

    def run_turn(self, on_text: Callable[[str], None], should_stop: Callable[[], bool]) -> Turn:
        resp = self._post()
        for attempt in range(MAX_RATE_RETRIES):
            if resp.status_code not in RETRY_STATUS:
                break
            # 429 = limite por minuto (comum no plano gratuito); 5xx = serviço sobrecarregado.
            # Nos dois casos costuma passar sozinho: espera e tenta de novo.
            if resp.status_code == 429:
                if _daily_quota(resp.text or ""):
                    resp.close()
                    raise ProviderError(
                        f"A cota diária gratuita do modelo '{self.model}' no {self.label} acabou. "
                        "Esperar alguns segundos não resolve: ela volta amanhã. Para continuar hoje, "
                        "escolha outro modelo em Configurações > Buscar modelos (cada modelo tem a própria "
                        "cota, ex.: um Flash-Lite) ou use o modelo local.")
                wait = _retry_delay(resp)
                reason = f"Limite de uso do {self.label} atingido"
            else:
                wait = min(90.0, 10.0 * (2 ** attempt))
                reason = f"{self.label} sobrecarregado no momento (erro {resp.status_code})"
            resp.close()
            self.notify(f"{reason}; aguardando {wait:.0f} s para continuar "
                        f"(tentativa {attempt + 1} de {MAX_RATE_RETRIES})…")
            end = time.monotonic() + wait
            while time.monotonic() < end:
                if should_stop():
                    return Turn(stop="cancelled")
                self.sleep(0.5)
            resp = self._post()
        if resp.status_code == 400 and self._stream_options:
            # Alguns serviços não aceitam stream_options; tenta de novo sem.
            resp.close()
            self._stream_options = False
            resp = self._post()
        if resp.status_code >= 400:
            detail = resp.text[:400]
            resp.close()
            where = "local" if not self.is_cloud else f"do {self.label}"
            if resp.status_code in (401, 403):
                raise ProviderError(f"Chave de API {where} recusada. Confira em Configurações.")
            if resp.status_code == 429:
                raise ProviderError(f"Limite de uso {where} atingido mesmo após esperar. Aguarde alguns "
                                    "minutos (ou até amanhã, se for o limite diário) e envie 'continue'.")
            if resp.status_code in (500, 502, 503, 504):
                raise ProviderError(f"O {self.label} continua sobrecarregado (erro {resp.status_code}). Isso é do "
                                    "lado do serviço e costuma passar em alguns minutos: aguarde e envie 'continue', "
                                    "ou escolha outro modelo em Configurações.")
            if resp.status_code == 404:
                raise ProviderError(
                    f"Modelo '{self.model}' não encontrado ou não está mais disponível. Em Configurações, "
                    f"clique em 'Buscar modelos' e escolha um da lista. (Resposta do serviço: {_short(detail)})")
            if self._has_images() and re.search(r"image|vision|multimodal|imagem", detail, re.I):
                raise ProviderError(
                    f"O modelo '{self.model}' não enxerga imagens. Para mockups em imagem use um modelo com "
                    "visão: Claude, Gemini, ou local gemma3/gemma4, qwen2.5vl, llava. "
                    f"(Resposta do serviço: {_short(detail)})")
            if "tool" in detail.lower() or "function" in detail.lower():
                raise ProviderError(
                    f"O modelo '{self.model}' não aceita ferramentas. "
                    "Escolha outro modelo com suporte a ferramentas (function calling)."
                )
            raise ProviderError(f"Modelo {where} respondeu erro {resp.status_code}: {detail}")

        text_parts: list[str] = []
        calls: dict[int, dict] = {}
        finish = "stop"
        usage = {}
        with resp:
            # O Ollama manda "text/event-stream" sem charset; sem isto o requests decodifica como
            # latin-1 e os acentos viram "mÃ©dia". O streaming da API é sempre UTF-8.
            resp.encoding = "utf-8"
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
                        shown = _THOUGHT_TAGS.sub("", delta["content"])
                        if shown:
                            on_text(shown)
                    for tc in delta.get("tool_calls") or []:
                        slot = calls.setdefault(tc.get("index", len(calls)),
                                                {"id": "", "name": "", "arguments": "", "extra": {}})
                        slot["id"] = tc.get("id") or slot["id"]
                        fn = tc.get("function") or {}
                        slot["name"] = fn.get("name") or slot["name"]
                        slot["arguments"] += fn.get("arguments") or ""
                        # Campos extras (ex.: assinatura de raciocínio do Gemini) precisam voltar intactos.
                        for k, v in tc.items():
                            if k not in ("index", "id", "type", "function"):
                                slot["extra"][k] = v
                    if choice.get("finish_reason"):
                        finish = choice["finish_reason"]

        tool_calls = []
        for i, slot in sorted(calls.items()):
            try:
                args = json.loads(slot["arguments"] or "{}")
            except ValueError:
                args = repair_json(slot["arguments"])  # None se não tiver conserto: o agente devolve erro
            tool_calls.append(ToolCall(slot["id"] or f"call_{i}", slot["name"], args))

        text = "".join(text_parts)
        if not tool_calls:
            # Modelos pequenos (ex.: qwen2.5-coder:3b) às vezes escrevem a chamada como texto JSON.
            recovered = _tool_calls_from_text(text)
            if recovered:
                for i, (name, args) in enumerate(recovered):
                    raw = json.dumps(args, ensure_ascii=False)
                    calls[i] = {"id": f"txt_{len(self.messages)}_{i}", "name": name, "arguments": raw, "extra": {}}
                    tool_calls.append(ToolCall(calls[i]["id"], name, args))
                text = ""
        assistant = {"role": "assistant", "content": text or None}
        if tool_calls:
            assistant["tool_calls"] = [{
                "id": c.id, "type": "function",
                "function": {"name": c.name, "arguments": calls[i]["arguments"] or "{}"},
                **calls[i]["extra"],
            } for i, c in zip(sorted(calls), tool_calls)]
        self.messages.append(assistant)

        stop = _STOP.get(finish, "end")
        if tool_calls and stop == "end":
            stop = "tool_use"  # alguns servidores informam "stop" mesmo com ferramentas
        return Turn(text=text, tool_calls=tool_calls, stop=stop,
                    input_tokens=usage.get("prompt_tokens", 0) or 0,
                    output_tokens=usage.get("completion_tokens", 0) or 0)

    def _compact_messages(self) -> list:
        """
        Economia de tokens: saídas de ferramenta antigas (leituras, comandos) vão resumidas.
        As mais recentes seguem completas; o histórico guardado não muda.
        """
        tool_idx = [i for i, m in enumerate(self.messages) if m.get("role") == "tool"]
        old = set(tool_idx[:-KEEP_FULL_TOOL_RESULTS])
        out = []
        for i, m in enumerate(self.messages):
            content = m.get("content") or ""
            if i in old and len(content) > COMPACT_TO:
                m = {**m, "content": content[:COMPACT_TO]
                     + f"\n... [saída antiga resumida para economizar: {len(content) - COMPACT_TO} caracteres "
                       "omitidos; leia de novo se precisar]"}
            out.append(m)
        return out

    def _post(self):
        payload = {
            "model": self.model,
            "messages": self._compact_messages(),
            "tools": _tools(),
            "stream": True,
            "temperature": 0.2,
        }
        if self._stream_options:
            payload["stream_options"] = {"include_usage": True}
        try:
            return self.http.post(f"{self.base_url}/chat/completions", json=payload,
                                  stream=True, timeout=(10, 600))
        except requests.RequestException as e:
            if self.is_cloud:
                raise ProviderError(f"Sem conexão com {self.label}. Verifique a internet.") from e
            raise ProviderError(
                f"Não consegui falar com o modelo local em {self.base_url}. "
                "Confira se o Ollama/LM Studio está aberto."
            ) from e

    def add_tool_results(self, results):
        for tid, out, err in results:
            self.messages.append({"role": "tool", "tool_call_id": tid,
                                  "content": ("ERRO: " + out) if err else out})

    def _has_images(self) -> bool:
        return any(isinstance(m.get("content"), list) and any(c.get("type") == "image_url" for c in m["content"])
                   for m in self.messages)

    def history_len(self) -> int:
        return len(self.messages)

    def truncate_history(self, length: int):
        del self.messages[max(1, length):]

    def export_messages(self) -> list:
        return super().export_messages()[1:]  # o prompt de sistema é refeito ao retomar

    def import_messages(self, messages: list):
        self.messages = self.messages[:1] + [m for m in messages if m.get("role") != "system"]
