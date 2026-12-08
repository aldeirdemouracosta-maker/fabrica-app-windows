import json

from app.agent.memory import MEMORY_FILE, add_note, load_memory, save_memory
from app.agent.overlay import Overlay
from app.agent.project_init import clean_markdown, init_prompt
from app.agent.session import AgentSession


def test_memory_notes_are_deduplicated_and_trimmed(tmp_path):
    assert load_memory(tmp_path) == ""
    add_note(tmp_path, "  testes   rodam com pytest -q ")
    add_note(tmp_path, "Testes rodam com PYTEST -q")          # repetida: ignora
    text = load_memory(tmp_path)
    assert text.count("pytest") == 1 and text.startswith("- testes rodam com pytest -q (")
    for i in range(40):
        add_note(tmp_path, f"fato número {i} " + "x" * 100)
    text = load_memory(tmp_path)
    assert len(text) <= 3000 and "fato número 39" in text and "pytest" not in text
    save_memory(tmp_path, "")
    assert load_memory(tmp_path) == ""


def test_agent_remembers_and_reads_memory(tmp_path):
    (tmp_path / "a.py").write_text("x = 1\n")
    replies = [{"thought": "", "action": "remember", "note": "a UI fica em app/ui"},
               {"thought": "", "action": "finish", "summary": "ok"}]
    prompts, events = [], []

    def chat(prompt):
        prompts.append(prompt)
        return json.dumps(replies.pop(0))

    result = AgentSession(chat, Overlay(tmp_path),
                          on_event=lambda e: events.append(e) if e["type"] == "memory" else None).run("x")
    assert "Anotado na memória do projeto: a UI fica em app/ui" in result.steps[0].observation
    assert (tmp_path / MEMORY_FILE).is_file() and result.changes == []   # fora do DIFF
    assert events == [{"type": "memory", "note": "a UI fica em app/ui"}]

    prompts.clear()
    replies[:] = [{"thought": "", "action": "finish", "summary": "ok"}]
    AgentSession(chat, Overlay(tmp_path)).run("y")
    assert "MEMÓRIA DO PROJETO" in prompts[0] and "a UI fica em app/ui" in prompts[0]


def test_init_prompt_collects_project_facts(tmp_path):
    (tmp_path / "README.md").write_text("# Calc\nCalculadora simples.\n")
    (tmp_path / "requirements.txt").write_text("pytest\n")
    (tmp_path / "calc.py").write_text("def soma(a, b):\n    return a + b\n")
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "config").write_text("segredo")
    prompt = init_prompt(tmp_path, "Python")
    assert "Calculadora simples" in prompt and "requirements.txt:\npytest" in prompt
    assert "calc.py" in prompt and "def soma" in prompt and "Tipo detectado: Python" in prompt
    assert "segredo" not in prompt and "AGENTS.md ATUAL" not in prompt
    (tmp_path / "AGENTS.md").write_text("regra antiga")
    assert "AGENTS.md ATUAL" in init_prompt(tmp_path) and "regra antiga" in init_prompt(tmp_path)


def test_clean_markdown_removes_fences_and_thinking():
    assert clean_markdown("<think>hmm</think>\n```markdown\n# AGENTS.md\nx\n```") == "# AGENTS.md\nx\n"
    assert clean_markdown("# AGENTS.md\n") == "# AGENTS.md\n"
    assert clean_markdown("  ") == ""
