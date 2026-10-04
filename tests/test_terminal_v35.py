"""v3.5: proteções para modelos locais pequenos, glob, @arquivo, Tab, /compactar e /contexto."""

from fabrica.agent.tools import ToolBox, normalize_call, repair_json, tool_name
from fabrica.providers.local_provider import _tool_calls_from_text
from tests.fake_llm import FakeLLM, text_turn, tool_turn
from tests.test_cli import _session, project  # noqa: F401  (fixture)


def test_tool_names_and_args_from_other_agents_are_understood():
    assert tool_name("bash") == "run_command" and tool_name("Read_File") == "read_file"
    assert tool_name("functions.edit_file") == "edit_file" and tool_name("read_fle") == "read_file"
    assert tool_name("str_replace") == "edit_file" and tool_name("apagar_tudo") is None
    name, args = normalize_call("edit", {"file_path": "a.py", "old_string": "x", "new_string": "y"})
    assert name == "edit_file" and args == {"path": "a.py", "old_text": "x", "new_text": "y"}
    name, args = normalize_call("todo_write", {"todos": ["ler", "testar"]})
    assert name == "update_plan" and args["steps"][1] == {"text": "testar", "status": "pendente"}
    # campo com o nome certo não é trocado
    assert normalize_call("search", {"pattern": "a", "query": "b"})[1]["pattern"] == "a"


def test_broken_json_is_repaired():
    assert repair_json('{"path": "a.py",}') == {"path": "a.py"}
    assert repair_json('{"path": "a.py"') == {"path": "a.py"}
    assert repair_json("{'path': 'a.py', 'recursive': True}") == {"path": "a.py", "recursive": True}
    assert repair_json("```json\n{\"command\": \"ls\"}\n```") == {"command": "ls"}
    assert repair_json("isto não é json") is None


def test_text_tool_calls_qwen_tags_and_aliases():
    text = '<tool_call>\n{"name": "bash", "arguments": {"cmd": "pytest -q"}}\n</tool_call>'
    assert _tool_calls_from_text(text) == [("run_command", {"cmd": "pytest -q"})]
    assert _tool_calls_from_text('{"name": "write", "arguments": "{\'path\': \'a.py\'}"}') == \
        [("write_file", {"path": "a.py"})]
    assert _tool_calls_from_text("Vou criar o arquivo agora.") == []


def test_glob_tool(tmp_path):
    (tmp_path / "src" / "sub").mkdir(parents=True)
    for rel in ("main.py", "src/app.py", "src/sub/teste_app.py", "src/notas.txt"):
        (tmp_path / rel).write_text("x", encoding="utf-8")
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "lib.py").write_text("x", encoding="utf-8")
    box = ToolBox(tmp_path)
    assert box.glob("*.py").splitlines() == ["main.py", "src/app.py", "src/sub/teste_app.py"]
    assert box.glob("src/**/*.py").splitlines() == ["src/app.py", "src/sub/teste_app.py"]
    assert box.glob("src/*.py") == "src/app.py"
    assert box.glob("**/teste_*") == "src/sub/teste_app.py"
    assert box.glob("*.rs") == "Nenhum arquivo encontrado."


def test_alias_names_and_broken_json_run_end_to_end(project):  # noqa: F811
    turns = [
        tool_turn("bash", '{"cmd": "echo olá",}'),                        # nome e campo de outro agente + vírgula
        tool_turn("Read", {"file_path": "src/app.py"}),
        text_turn("Pronto."),
    ]
    with FakeLLM(turns) as llm:
        s, out = _session(project, llm.url, [], mode="auto")
        result = s.run_task("veja o app")
        sent = llm.requests
    assert result.error is None and result.final_text.strip() == "Pronto."
    tool_msgs = [m["content"] for m in sent[-1]["messages"] if m["role"] == "tool"]
    assert "olá" in tool_msgs[0] and "return a - b" in tool_msgs[1]


def test_repeated_calls_are_blocked_and_loop_stops(project):  # noqa: F811
    same = {"path": "src/app.py"}
    turns = [tool_turn("read_file", same) for _ in range(6)] + [text_turn("nunca chega")]
    with FakeLLM(turns) as llm:
        s, out = _session(project, llm.url, [], mode="auto")
        result = s.run_task("leia o app")
        sent = llm.requests
    text = out.getvalue()
    assert "pela 3ª vez" in text and "repetindo as mesmas ações" in text
    assert result.stopped and len(sent) == 5            # 2 leituras, 3 bloqueios e parou
    assert "Não repita" in sent[-1]["messages"][-1]["content"]


def test_edit_between_reads_is_not_a_loop(project):  # noqa: F811
    read = {"path": "src/app.py"}
    turns = [tool_turn("read_file", read), tool_turn("read_file", read),
             tool_turn("edit_file", {"path": "src/app.py", "old_text": "a - b", "new_text": "a + b"}),
             tool_turn("read_file", read), tool_turn("read_file", read), text_turn("ok")]
    with FakeLLM(turns) as llm:
        s, out = _session(project, llm.url, [], mode="auto")
        result = s.run_task("corrija")
    assert "barrada" not in out.getvalue() and result.final_text.strip() == "ok"


def test_mentions_attach_files_and_tab_completion(project):  # noqa: F811
    with FakeLLM([text_turn("É uma soma com bug.")]) as llm:
        s, out = _session(project, llm.url, [])
        s.run_task("explique @src/app.py e @nao_existe.py.")
        sent = llm.requests
    msg = sent[0]["messages"][-1]["content"]
    assert msg.startswith("explique @src/app.py") and "Arquivo src/app.py:" in msg and "return a - b" in msg
    assert "nao_existe" not in msg.split("\n\n", 1)[1]
    assert "ℹ Anexado: src/app.py" in out.getvalue() and "Arquivo src/app.py:" not in out.getvalue()
    assert s.completions("/co", "/co") == ["/commit ", "/compactar ", "/contexto "]
    assert s.completions("/ia ol", "ol") == ["ollama "]
    assert s.completions("veja @sr", "@sr") == ["@src/"]
    assert s.completions("veja @src/a", "@src/a") == ["@src/app.py"]
    assert s.completions("veja @../", "@../") == []                 # nada fora do projeto


def test_compact_and_auto_compact_when_context_fills(project):  # noqa: F811
    turns = [text_turn("Primeira resposta.", prompt_tokens=14_000),   # 85% de 16384
             text_turn("Objetivo: corrigir soma. Feito: nada ainda."),   # resumo pedido automaticamente
             text_turn("Segunda resposta.", prompt_tokens=900)]
    with FakeLLM(turns) as llm:
        s, out = _session(project, llm.url, [])
        s.run_task("olá")
        assert s.context_percent() == 85
        s.run_task("continue")
        sent = llm.requests
    text = out.getvalue()
    assert "quase cheio (85%)" in text
    assert "Não use ferramentas" in sent[1]["messages"][-1]["content"]
    first = sent[2]["messages"]
    assert len([m for m in first if m["role"] == "user"]) == 1        # conversa recomeçou só com o resumo
    assert "Objetivo: corrigir soma" in first[-1]["content"] and first[-1]["content"].endswith("continue")
    assert s.context_used == 900


def test_context_command_and_manual_compact(project):  # noqa: F811
    with FakeLLM([text_turn("oi", prompt_tokens=4096), text_turn("resumo curto")]) as llm:
        s, out = _session(project, llm.url, [])
        s.command("/compactar")
        s.run_task("olá")
        s.command("/contexto")
        s.command("/contexto 8192")
        s.command("/contexto 10")
        s.command("/compactar")
    text = out.getvalue()
    assert "Nada para compactar." in text
    assert "4.096 de 16.384 tokens (25%)" in text and "4.096 de 8.192 tokens (50%)" in text
    assert "Use: /contexto" in text and s.settings.context_tokens == 8192
    assert "Conversa compactada (o contexto estava em 50%)." in text
    assert "resumo curto" in s.agent.pending_context and not s.agent.has_history()
