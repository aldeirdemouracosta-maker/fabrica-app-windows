"""v3.6: a IA pergunta no meio da tarefa, modo plano, compactação mantendo o agente."""

from fabrica.agent.agent import Agent, Callbacks
from fabrica.agent.mentions import expand_mentions
from fabrica.providers.local_provider import LocalProvider
from tests.fake_llm import FakeLLM, text_turn, tool_turn
from tests.test_cli import _session, project  # noqa: F401  (fixture)


def test_ai_asks_user_mid_task_with_options(project):  # noqa: F811
    turns = [tool_turn("ask_user", {"question": "Qual biblioteca de testes?", "options": ["pytest", "unittest"]}),
             tool_turn("ask", {"prompt": "Posso apagar o arquivo antigo?"}),
             text_turn("Feito com pytest.")]
    with FakeLLM(turns) as llm:
        s, out = _session(project, llm.url, ["1", "não, mantenha"])
        result = s.run_task("crie os testes")
        sent = llm.requests
    text = out.getvalue()
    assert "? Qual biblioteca de testes?" in text and "[1] pytest" in text and "[2] unittest" in text
    tools = [m["content"] for m in sent[-1]["messages"] if m["role"] == "tool"]
    assert tools == ["Resposta do usuário: pytest", "Resposta do usuário: não, mantenha"]
    assert result.final_text.strip() == "Feito com pytest."


def test_question_without_answer_in_exec_mode(project):  # noqa: F811
    turns = [tool_turn("ask_user", {"question": "Qual nome?"}), text_turn("Usei 'app'.")]
    with FakeLLM(turns) as llm:
        s, out = _session(project, llm.url, [])
        s.interactive = False
        s.run_task("crie")
        sent = llm.requests
    tool = [m["content"] for m in sent[-1]["messages"] if m["role"] == "tool"][0]
    assert "não pôde responder" in tool and "Qual nome?" not in out.getvalue()


def test_plan_mode_blocks_changes_then_runs_after_approval(project):  # noqa: F811
    turns = [tool_turn("read_file", {"path": "src/app.py"}),
             tool_turn("edit_file", {"path": "src/app.py", "old_text": "a - b", "new_text": "a + b"}),
             text_turn("Plano:\n1. Trocar a - b por a + b em src/app.py\n2. Rodar os testes"),
             tool_turn("edit_file", {"path": "src/app.py", "old_text": "a - b", "new_text": "a + b"}),
             text_turn("✓ Feito.")]
    with FakeLLM(turns) as llm:
        s, out = _session(project, llm.url, ["s", "s"])          # executar? s ; permitir edição? s
        s.command("/plano corrija a soma")
        sent = llm.requests
    first = sent[0]["messages"][-1]["content"]
    assert first.startswith("MODO PLANO:") and first.endswith("Pedido: corrija a soma")
    blocked = [m["content"] for m in sent[2]["messages"] if m["role"] == "tool"][-1]
    assert "modo plano" in blocked and "Somente leitura" not in blocked
    assert "Executar este plano?" in out.getvalue()
    assert sent[3]["messages"][-1]["content"].startswith("Plano aprovado.")
    assert "return a + b" in (project / "src" / "app.py").read_text(encoding="utf-8")
    assert s.agent.read_only is False


def test_plan_mode_declined_changes_nothing(project):  # noqa: F811
    with FakeLLM([text_turn("Plano: 1. mudar tudo")]) as llm:
        s, out = _session(project, llm.url, ["n"])
        s.command("/plano refatore")
        s.command("/plano")
        assert len(llm.requests) == 1
    assert "Plano não executado" in out.getvalue() and "Use: /plano <pedido>" in out.getvalue()
    assert "return a - b" in (project / "src" / "app.py").read_text(encoding="utf-8")


def test_agent_compact_keeps_agent_and_falls_back_without_ai(project):  # noqa: F811
    with FakeLLM([text_turn("primeira"), tool_turn("read_file", {"path": "x"}), text_turn("ok")]) as llm:
        agent = Agent(LocalProvider(llm.url, "m", "sistema"), project, callbacks=Callbacks())
        assert agent.compact() is False                          # sem conversa
        agent.run("objetivo: somar números")
        assert agent.compact([{"text": "testar", "status": "pendente"}]) is True
        # a IA tentou usar ferramenta em vez de resumir: resumo simples, sem IA
        assert "objetivo: somar números" in agent.pending_context and "[pendente] testar" in agent.pending_context
        assert not agent.has_history()
        agent.run("continue")
        sent = llm.requests
    msgs = sent[-1]["messages"]
    assert msgs[0]["role"] == "system" and len(msgs) == 2
    assert msgs[1]["content"].startswith("Resumo da conversa") and msgs[1]["content"].endswith("continue")
    assert agent.pending_context == ""


def test_shared_mentions(project):  # noqa: F811
    text, files = expand_mentions(project, "veja @src/app.py, e @../fora.txt")
    assert files == ["src/app.py"] and "return a - b" in text
