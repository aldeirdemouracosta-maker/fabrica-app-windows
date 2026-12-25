"""Ferramentas do agente: edição tolerante, leitura por trechos, busca, checagem rápida."""
import json

import pytest

from app.agent.lint import quick_check
from app.agent.overlay import Overlay, AgentToolError, fuzzy_replace
from app.agent.session import AgentSession, load_project_instructions

CODE = (
    "class Calc:\n"
    "    def add(self, a, b):\n"
    "        return a - b   \n"
    "\n"
    "    def sub(self, a, b):\n"
    "        return a - b\n"
)


def test_fuzzy_edit_tolerates_indentation_and_trailing_spaces():
    # O modelo mandou sem indentação e sem os espaços do fim da linha.
    old = "def add(self, a, b):\n    return a - b"
    new = "def add(self, a, b):\n    return a + b"
    out = fuzzy_replace(CODE, old, new)
    assert "    def add(self, a, b):\n        return a + b\n" in out
    assert out.count("return a - b") == 1  # sub() intacta


def test_fuzzy_edit_refuses_ambiguous_match():
    assert fuzzy_replace(CODE, "return a - b", "return 0") is None


def test_overlay_edit_uses_fuzzy_only_when_exact_fails(tmp_path):
    (tmp_path / "c.py").write_text(CODE)
    ov = Overlay(tmp_path)
    ov.edit("c.py", "  def add(self, a, b):\n      return a - b", "  def add(self, a, b):\n      return a * b")
    assert "        return a * b" in ov.changes["c.py"]
    with pytest.raises(AgentToolError):
        ov.edit("c.py", "nada parecido", "x")


def test_read_line_ranges(tmp_path):
    (tmp_path / "big.py").write_text("".join(f"linha {i}\n" for i in range(1, 501)))
    ov = Overlay(tmp_path)
    part = ov.read_for_model("big.py", 100, 102)
    assert part.startswith("[linhas 100-102 de 500]") and "linha 101" in part and "linha 103" not in part
    with pytest.raises(AgentToolError):
        ov.read_for_model("big.py", 900, 950)


def test_search_includes_pending_changes(tmp_path):
    (tmp_path / "a.py").write_text("valor = 1\n")
    ov = Overlay(tmp_path)
    ov.write("b.py", "valor = 2\n")
    hits = ov.search("VALOR")
    assert any(h.startswith("a.py:1") for h in hits) and any(h.startswith("b.py:1") for h in hits)


def test_quick_check():
    assert quick_check("a.py", "def f(:\n") and "sintaxe" in quick_check("a.py", "def f(:\n")[0]
    assert quick_check("a.py", "x = 1\n") == []
    assert "JSON" in quick_check("a.json", "{nope}")[0]
    assert quick_check("a.txt", "qualquer coisa") == []


def test_quick_check_ruff_undefined_name():
    import shutil
    if not shutil.which("ruff"):
        pytest.skip("ruff não instalado")
    problems = quick_check("a.py", "def f():\n    return nome_inexistente\n")
    assert problems and "F821" in problems[0]


def scripted(*replies):
    queue = [json.dumps(r) for r in replies]
    prompts = []

    def chat(prompt):
        prompts.append(prompt)
        return queue.pop(0) if len(queue) > 1 else queue[0]
    chat.prompts = prompts
    return chat


def test_agent_gets_lint_feedback_and_project_instructions(tmp_path):
    (tmp_path / "AGENTS.md").write_text("Use sempre aspas duplas.")
    (tmp_path / "m.py").write_text("x = 1\n")
    chat = scripted(
        {"thought": "", "action": "write_file", "path": "novo.py", "content": "def f(:\n"},
        {"thought": "", "action": "finish", "summary": "ok"},
    )
    result = AgentSession(chat, Overlay(tmp_path)).run("x")
    assert result.steps[0].ok is False and "erro de sintaxe" in result.steps[0].observation
    assert "Use sempre aspas duplas." in chat.prompts[0]
    assert "erro de sintaxe" in chat.prompts[1]


def test_load_project_instructions_limits_size(tmp_path):
    (tmp_path / "AGENTS.md").write_text("a" * 10000)
    assert len(load_project_instructions(tmp_path)) <= 4000
    assert load_project_instructions(tmp_path / "nao-existe") == ""


def test_tidy_edit_only_touches_changed_lines():
    from app.agent.lint import tidy_edit
    before = "def f():   \n    return 1\n"            # espaço antigo do usuário: fica
    after = "def f():   \n    return 1\n\ndef g():  \n\treturn 2"
    text, notes = tidy_edit("m.py", before, after)
    assert text == "def f():   \n    return 1\n\ndef g():\n    return 2\n"
    assert len(notes) == 3


def test_tidy_edit_keeps_crlf_and_markdown_breaks():
    from app.agent.lint import tidy_edit
    text, notes = tidy_edit("a.txt", "a\r\nb\r\n", "a\r\nb\nc\n")
    assert text == "a\r\nb\r\nc\r\n" and any("CRLF" in n for n in notes)
    md, _ = tidy_edit("LEIA.md", "x\n", "x  \ny\n")
    assert md == "x  \ny\n"
    same, none = tidy_edit("m.py", "a = 1\n", "a = 2\n")
    assert same == "a = 2\n" and none == []


def test_agent_edit_is_tidied_and_reported(tmp_path):
    (tmp_path / "m.py").write_bytes(b"x = 1\n")
    chat = scripted(
        {"thought": "", "action": "read_file", "path": "m.py"},
        {"thought": "", "action": "edit_file", "path": "m.py", "old": "x = 1", "new": "x = 2   "},
        {"thought": "", "action": "finish", "summary": "ok"},
    )
    result = AgentSession(chat, Overlay(tmp_path)).run("x")
    assert "ajustes automáticos: espaços no fim de 1 linha(s) removidos" in result.steps[1].observation
    assert result.changes[0].content == "x = 2\n"
