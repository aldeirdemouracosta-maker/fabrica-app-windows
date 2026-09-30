import json
from types import SimpleNamespace

from fabrica.core.redaction import MASK, redact
from fabrica.providers.anthropic_provider import AnthropicProvider, request_options, usage_cost
from fabrica.providers.local_provider import LocalProvider


# ---------------------------------------------------------------- Claude

class FakeStream:
    def __init__(self, message, events):
        self.message, self.events = message, events

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def __iter__(self):
        return iter(self.events)

    def get_final_message(self):
        return self.message


class FakeAnthropicClient:
    def __init__(self, message, events):
        self.calls = []
        outer = self

        class Messages:
            def stream(self, **kwargs):
                outer.calls.append(kwargs)
                return FakeStream(message, events)

        self.beta = SimpleNamespace(messages=Messages())


def test_anthropic_turn_with_tool_call():
    usage = SimpleNamespace(input_tokens=100, output_tokens=50,
                            cache_read_input_tokens=1000, cache_creation_input_tokens=0)
    content = [
        SimpleNamespace(type="text", text="Vou ler."),
        SimpleNamespace(type="tool_use", id="t1", name="read_file", input={"path": "a.py"}),
    ]
    message = SimpleNamespace(content=content, stop_reason="tool_use", usage=usage)
    client = FakeAnthropicClient(message, [SimpleNamespace(type="text", text="Vou ler.")])
    provider = AnthropicProvider("", "claude-opus-5", "sistema", client=client)
    provider.add_user("oi")
    streamed = []
    turn = provider.run_turn(streamed.append, lambda: False)

    assert streamed == ["Vou ler."]
    assert turn.stop == "tool_use" and turn.tool_calls[0].args == {"path": "a.py"}
    assert turn.input_tokens == 1100
    kwargs = client.calls[0]
    assert kwargs["fallbacks"] == "default" and kwargs["cache_control"] == {"type": "ephemeral"}
    assert any(t.get("eager_input_streaming") for t in kwargs["tools"])
    provider.add_tool_results([("t1", "conteúdo", False)])
    assert provider.messages[-1]["content"][0]["tool_use_id"] == "t1"


def test_request_options_per_model():
    assert "fallbacks" not in request_options("claude-sonnet-5")
    assert "output_config" not in request_options("claude-haiku-4-5")


def test_usage_cost():
    usage = SimpleNamespace(input_tokens=1_000_000, output_tokens=1_000_000,
                            cache_read_input_tokens=0, cache_creation_input_tokens=0)
    assert usage_cost("claude-opus-5", usage) == 30.0


# ---------------------------------------------------------------- Local

class FakeResponse:
    status_code = 200
    text = ""

    def __init__(self, chunks):
        self.lines = [f"data: {json.dumps(c)}" for c in chunks] + ["data: [DONE]"]

    def iter_lines(self, decode_unicode=True):
        return iter(self.lines)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeSession:
    def __init__(self, chunks):
        self.chunks, self.payloads = chunks, []

    def post(self, url, json=None, stream=False, timeout=None):
        self.payloads.append(json)
        return FakeResponse(self.chunks)


def test_local_provider_assembles_streamed_tool_call():
    chunks = [
        {"choices": [{"delta": {"content": "Lendo"}}]},
        {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "c1",
                                                "function": {"name": "read_file", "arguments": '{"pa'}}]}}]},
        {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": 'th": "a.py"}'}}]},
                      "finish_reason": "tool_calls"}]},
        {"choices": [], "usage": {"prompt_tokens": 12, "completion_tokens": 3}},
    ]
    session = FakeSession(chunks)
    provider = LocalProvider("http://x/v1", "qwen", "sistema", session=session)
    provider.add_user("oi")
    turn = provider.run_turn(lambda t: None, lambda: False)
    assert turn.text == "Lendo" and turn.stop == "tool_use"
    assert turn.tool_calls[0].args == {"path": "a.py"} and turn.tool_calls[0].id == "c1"
    assert turn.input_tokens == 12
    assert provider.messages[-1]["tool_calls"][0]["function"]["name"] == "read_file"
    provider.add_tool_results([("c1", "print()", False)])
    assert provider.messages[-1] == {"role": "tool", "tool_call_id": "c1", "content": "print()"}
    provider.truncate_history(0)
    assert provider.messages[0]["role"] == "system" and len(provider.messages) == 1


# ---------------------------------------------------------------- Segredos

def test_redaction():
    text = ("ANTHROPIC_API_KEY=sk-ant-api03-abcdefghijklmnopqrstuv\n"
            "token: ghp_abcdefghijklmnopqrstuvwxyz123456\n"
            'password = "minhaSenhaForte"\n'
            "nome = 'Maria'\n")
    masked, count = redact(text)
    assert count >= 3
    assert "abcdefghijklmnop" not in masked and "minhaSenhaForte" not in masked
    assert "nome = 'Maria'" in masked and MASK in masked


def test_cloud_provider_sends_key_and_echoes_extra_fields():
    chunks = [
        {"choices": [{"delta": {"tool_calls": [{"id": "g1", "function": {"name": "list_dir", "arguments": '{"path": "."}'},
                                                "extra_content": {"google": {"thought_signature": "abc"}}}]},
                      "finish_reason": "stop"}]},
    ]
    session = FakeSession(chunks)
    session.headers = {}
    provider = LocalProvider("https://g/v1beta/openai", "gemini-x", "sistema", session=session,
                             api_key="AIzaTESTE", label="Google Gemini")
    assert provider.is_cloud and session.headers["Authorization"] == "Bearer AIzaTESTE"
    provider.add_user("oi")
    turn = provider.run_turn(lambda t: None, lambda: False)
    assert turn.stop == "tool_use" and turn.tool_calls[0].args == {"path": "."}
    sent = provider.messages[-1]["tool_calls"][0]
    assert sent["extra_content"] == {"google": {"thought_signature": "abc"}}


def test_cloud_key_names_are_separate():
    from fabrica.core.secrets import cloud_key_name
    assert cloud_key_name("Google Gemini") == "cloud_key_googlegemini"
    assert cloud_key_name("OpenAI") != cloud_key_name("Groq")


def test_gemini_model_list_filters_non_chat(monkeypatch):
    from fabrica.providers import local_provider

    class R:
        def raise_for_status(self):
            pass

        def json(self):
            return {"models": [
                {"name": "models/gemini-9-flash", "supportedGenerationMethods": ["generateContent"]},
                {"name": "models/gemini-9-pro", "supportedGenerationMethods": ["generateContent"]},
                {"name": "models/text-embedding-9", "supportedGenerationMethods": ["embedContent"]},
                {"name": "models/gemini-9-flash-tts", "supportedGenerationMethods": ["generateContent"]},
            ]}

    calls = []
    monkeypatch.setattr(local_provider.requests, "get", lambda url, **kw: calls.append((url, kw)) or R())
    models = local_provider.list_models("https://generativelanguage.googleapis.com/v1beta/openai", api_key="AIzaX")
    assert models == ["gemini-9-pro", "gemini-9-flash"]
    assert calls[0][1]["headers"] == {"x-goog-api-key": "AIzaX"}


def test_404_message_includes_service_detail():
    import pytest
    from fabrica.providers.base import ProviderError

    class Resp:
        status_code = 404
        text = '[{"error": {"code": 404, "message": "models/x is not found for API version v1main"}}]'

        def close(self):
            pass

    class S:
        headers = {}

        def post(self, *a, **k):
            return Resp()

    p = LocalProvider("https://generativelanguage.googleapis.com/v1beta/openai", "x", "s", session=S(),
                      api_key="k", label="Google Gemini")
    p.add_user("oi")
    with pytest.raises(ProviderError) as e:
        p.run_turn(lambda t: None, lambda: False)
    assert "Buscar modelos" in str(e.value) and "is not found" in str(e.value)


def test_rate_limit_waits_and_retries():
    class Resp429:
        status_code = 429
        headers = {}
        text = '{"error": {"details": [{"retryDelay": "7s"}]}}'

        def close(self):
            pass

    ok = FakeResponse([{"choices": [{"delta": {"content": "<thought>pensei</thought>Pronto"}, "finish_reason": "stop"}]}])

    class S:
        headers = {}
        calls = 0

        def post(self, *a, **k):
            S.calls += 1
            return Resp429() if S.calls == 1 else ok

    p = LocalProvider("https://g/v1beta/openai", "m", "s", session=S(), api_key="k", label="Google Gemini")
    waited, notes, shown = [], [], []
    p.sleep = lambda sec: waited.append(sec)
    p.notify = notes.append
    import fabrica.providers.local_provider as lp
    real = lp.time.monotonic
    clock = [0.0]
    lp.time.monotonic = lambda: clock.__setitem__(0, clock[0] + 1) or clock[0]
    try:
        p.add_user("oi")
        turn = p.run_turn(shown.append, lambda: False)
    finally:
        lp.time.monotonic = real
    assert turn.stop == "end" and S.calls == 2
    assert "aguardando 7 s" in notes[0]
    assert "".join(shown) == "penseiPronto"


def test_overloaded_503_is_retried():
    class Resp503:
        status_code = 503
        headers = {}
        text = '{"error": {"code": 503, "message": "high demand"}}'

        def close(self):
            pass

    ok = FakeResponse([{"choices": [{"delta": {"content": "ok"}, "finish_reason": "stop"}]}])

    class S:
        headers = {}
        calls = 0

        def post(self, *a, **k):
            S.calls += 1
            return Resp503() if S.calls < 3 else ok

    p = LocalProvider("https://g/v1beta/openai", "m", "s", session=S(), api_key="k", label="Google Gemini")
    notes = []
    p.sleep = lambda sec: None
    p.notify = notes.append
    import fabrica.providers.local_provider as lp
    real = lp.time.monotonic
    clock = [0.0]
    lp.time.monotonic = lambda: clock.__setitem__(0, clock[0] + 5) or clock[0]
    try:
        p.add_user("oi")
        turn = p.run_turn(lambda t: None, lambda: False)
    finally:
        lp.time.monotonic = real
    assert turn.text == "ok" and S.calls == 3
    assert "sobrecarregado" in notes[0] and "erro 503" in notes[0]


def test_daily_quota_stops_immediately():
    import pytest
    from fabrica.providers.base import ProviderError

    class Resp429:
        status_code = 429
        headers = {}
        text = ('{"error": {"code": 429, "details": [{"violations": [{"quotaId": '
                '"GenerateRequestsPerDayPerProjectPerModel-FreeTier"}]}, {"retryDelay": "59s"}]}}')

        def close(self):
            pass

    class S:
        headers = {}
        calls = 0

        def post(self, *a, **k):
            S.calls += 1
            return Resp429()

    p = LocalProvider("https://g/v1beta/openai", "gemini-x", "s", session=S(), api_key="k", label="Google Gemini")
    p.sleep = lambda sec: None
    p.add_user("oi")
    with pytest.raises(ProviderError) as e:
        p.run_turn(lambda t: None, lambda: False)
    assert "cota diária" in str(e.value) and S.calls == 1


def test_old_tool_outputs_are_compacted_before_sending():
    session = FakeSession([{"choices": [{"delta": {"content": "ok"}, "finish_reason": "stop"}]}])
    p = LocalProvider("http://x/v1", "m", "s", session=session)
    p.add_user("oi")
    for i in range(10):
        p.messages.append({"role": "assistant", "content": None, "tool_calls": [
            {"id": f"c{i}", "type": "function", "function": {"name": "read_file", "arguments": "{}"}}]})
        p.add_tool_results([(f"c{i}", "x" * 5000, False)])
    p.run_turn(lambda t: None, lambda: False)
    sent = [m["content"] for m in session.payloads[0]["messages"] if m["role"] == "tool"]
    assert len(sent) == 10
    assert all(len(c) < 800 and "resumida" in c for c in sent[:4])
    assert all(len(c) == 5000 for c in sent[4:])
    assert all(len(m["content"]) == 5000 for m in p.messages if m.get("role") == "tool")  # histórico intacto


def test_tool_call_written_as_text_is_recovered():
    text = '{\n  "name": "read_file",\n  "arguments": {\n    "path": "tatu-escavador-3/main.py"\n  }\n}'
    session = FakeSession([{"choices": [{"delta": {"content": text}, "finish_reason": "stop"}]}])
    p = LocalProvider("http://x/v1", "qwen2.5-coder:3b", "s", session=session)
    p.add_user("oi")
    turn = p.run_turn(lambda t: None, lambda: False)
    assert turn.stop == "tool_use"
    assert turn.tool_calls[0].name == "read_file"
    assert turn.tool_calls[0].args == {"path": "tatu-escavador-3/main.py"}
    assert p.messages[-1]["tool_calls"][0]["function"]["name"] == "read_file"


def test_plain_text_is_not_mistaken_for_tool_call():
    from fabrica.providers.local_provider import _tool_calls_from_text
    assert _tool_calls_from_text("O projeto está pronto.") == []
    assert _tool_calls_from_text('{"name": "apagar_tudo", "arguments": {}}') == []
    fenced = '```json\n{"name": "list_dir", "arguments": {"path": "."}}\n```'
    assert _tool_calls_from_text(fenced) == [("list_dir", {"path": "."})]
