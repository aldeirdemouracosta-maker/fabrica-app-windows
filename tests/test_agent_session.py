import json

import pytest

from app.agent.overlay import Overlay, AgentToolError
from app.agent.session import AgentSession, gates_on_overlay


def scripted(*replies):
    """Modelo falso: devolve as respostas em ordem e guarda os prompts."""
    queue = [r if isinstance(r, str) else json.dumps(r) for r in replies]
    prompts = []

    def chat(prompt):
        prompts.append(prompt)
        return queue.pop(0) if len(queue) > 1 else queue[0]

    chat.prompts = prompts
    return chat


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "proj"
    (root / "tests").mkdir(parents=True)
    (root / "calc.py").write_text("def add(a, b):\n    return a - b\n")
    (root / "tests" / "test_calc.py").write_text(
        "import sys, pathlib\nsys.path.insert(0, str(pathlib.Path(__file__).parents[1]))\n"
        "from calc import add\n\ndef test_add():\n    assert add(2, 2) == 4\n"
    )
    return root


def test_green_mode_fixes_bug_without_touching_disk(project):
    chat = scripted(
        {"thought": "ver o código", "action": "read_file", "path": "calc.py"},
        {"thought": "corrigir", "action": "edit_file", "path": "calc.py",
         "old": "return a - b", "new": "return a + b"},
        {"thought": "testar", "action": "run_gates"},
        {"thought": "pronto", "action": "finish", "summary": "soma corrigida"},
    )
    session = AgentSession(chat, Overlay(project), gates_fn=gates_on_overlay("Python", 60),
                           green_mode=True)
    result = session.run("Faça os testes passarem.")

    assert result.status == "finished"
    assert result.summary == "soma corrigida"
    assert result.gates_green is True
    assert result.steps[0].action == "run_gates" and result.steps[0].ok is False  # começou vermelho
    assert "+    return a + b" in result.diff
    assert [c.path for c in result.changes] == ["calc.py"]
    assert "a - b" in (project / "calc.py").read_text()  # nada gravado sem aprovação
    assert "FAIL" in chat.prompts[0]  # o modelo viu a falha inicial


def test_finish_refused_while_red_in_green_mode(project):
    chat = scripted({"thought": "acho que acabou", "action": "finish", "summary": "x"})
    session = AgentSession(chat, Overlay(project), gates_fn=gates_on_overlay("Python", 60),
                           green_mode=True, max_steps=2)
    result = session.run("Faça os testes passarem.")
    assert result.status == "max_steps"
    assert "Recusado" in result.steps[1].observation


def test_invalid_replies_stop_session(project):
    result = AgentSession(scripted("não sou json"), Overlay(project)).run("x")
    assert result.status == "error"
    assert len(result.steps) == 3


def test_tool_errors_are_observations_not_crashes(project):
    chat = scripted(
        {"thought": "", "action": "read_file", "path": "calc.py"},
        {"thought": "", "action": "edit_file", "path": "calc.py", "old": "inexistente", "new": "x"},
        {"thought": "", "action": "read_file", "path": "../fora.txt"},
        {"thought": "", "action": "finish", "summary": "ok"},
    )
    result = AgentSession(chat, Overlay(project)).run("x")
    assert result.status == "finished"
    assert "não encontrado" in result.steps[1].observation
    assert "fora do projeto" in result.steps[2].observation
    assert result.changes == []


def test_edit_requires_reading_the_file_first(project):
    """Caso real (Qwen 7B): editou sem ler e deixou a linha antiga no arquivo."""
    chat = scripted(
        {"thought": "", "action": "edit_file", "path": "calc.py",
         "old": "def add(a, b):", "new": "def add(a, b):\n    return a + b"},
        {"thought": "", "action": "write_file", "path": "calc.py", "content": "x = 1\n"},
        {"thought": "", "action": "write_file", "path": "novo.py", "content": "y = 2\n"},
        {"thought": "", "action": "edit_file", "path": "novo.py", "old": "y = 2", "new": "y = 3"},
        {"thought": "", "action": "read_file", "path": "./calc.py"},
        {"thought": "", "action": "edit_file", "path": "calc.py", "old": "return a - b", "new": "return a + b"},
        {"thought": "", "action": "finish", "summary": "ok"},
    )
    result = AgentSession(chat, Overlay(project)).run("x")
    obs = [s.observation for s in result.steps]
    assert "Leia calc.py com read_file" in obs[0] and "Leia calc.py" in obs[1]
    assert result.steps[2].ok and result.steps[3].ok      # arquivo novo: não precisa ler
    assert result.steps[5].ok
    assert {c.path: c.content for c in result.changes} == {
        "calc.py": "def add(a, b):\n    return a + b\n", "novo.py": "y = 3\n"}


def test_repetition_is_stopped(project):
    chat = scripted({"thought": "", "action": "read_file", "path": "calc.py"})
    result = AgentSession(chat, Overlay(project), max_steps=10).run("x")
    assert result.status == "error"
    assert len(result.steps) == 4
    assert "Mude de estratégia" in result.steps[2].observation      # avisa antes de abortar


def test_cancel_stops_before_next_step(project):
    calls = []
    session = AgentSession(scripted({"thought": "", "action": "list_files"}), Overlay(project),
                           should_stop=lambda: len(calls) > 0,
                           on_event=lambda e: calls.append(e) if e["type"] == "step" else None)
    result = session.run("x")
    assert result.status == "cancelled"
    assert len(result.steps) == 1


def test_prompt_stays_within_context_budget(project):
    (project / "big.py").write_text("x = 1\n" * 5000)
    reads = [{"thought": "", "action": "read_file", "path": p}
             for p in ("big.py", "calc.py", "big.py", "tests/test_calc.py", "big.py")]
    chat = scripted(*reads, {"thought": "", "action": "finish", "summary": "ok"})
    session = AgentSession(chat, Overlay(project), context_tokens=4096, max_tokens=1024)
    session.run("x")
    assert max(len(p) for p in chat.prompts) <= (4096 - 1024) * 3


def test_overlay_edit_rules_and_new_files(project):
    ov = Overlay(project)
    with pytest.raises(AgentToolError):
        ov.edit("calc.py", "a", "z")  # "a" aparece várias vezes
    ov.write("pkg/novo.py", "print('oi')\n")
    assert "pkg/novo.py" in ov.list_files()
    assert ov.search("print('oi')") == ["pkg/novo.py:1: print('oi')"]
    with pytest.raises(AgentToolError):
        ov.write(".git/config", "x")
    assert not (project / "pkg").exists()


def test_os_errors_from_bad_paths_do_not_end_session(project):
    long_name = "x" * 300 + ".py"   # o sistema recusa: File name too long
    chat = scripted(
        {"thought": "", "action": "read_file", "path": long_name},
        {"thought": "", "action": "write_file", "path": long_name, "content": "a"},
        {"thought": "", "action": "finish", "summary": "ok"},
    )
    result = AgentSession(chat, Overlay(project)).run("x")
    assert result.status == "finished"
    assert result.steps[0].ok is False and "ERRO" in result.steps[0].observation


def test_edit_shows_resulting_snippet_with_line_numbers(project):
    """O modelo vê o resultado da edição: a linha velha que sobrou fica visível."""
    chat = scripted(
        {"thought": "", "action": "read_file", "path": "calc.py"},
        {"thought": "", "action": "edit_file", "path": "calc.py",
         "old": "def add(a, b):", "new": "def add(a, b):\n    return a + b"},
        {"thought": "", "action": "finish", "summary": "ok"},
    )
    result = AgentSession(chat, Overlay(project)).run("x")
    obs = result.steps[1].observation
    assert "Trecho atual (linhas 1-3)" in obs
    assert "2 |     return a + b" in obs and "3 |     return a - b" in obs
    assert "3 |     return a - b" in chat.prompts[2]   # chegou ao modelo


def test_edited_snippet_limits_size():
    from app.agent.overlay import edited_snippet
    before = "".join(f"x{i} = {i}\n" for i in range(200))
    after = before.replace("x10 = 10", "x10 = 0").replace("x150 = 150", "x150 = 0")
    text = edited_snippet(before, after, max_lines=40)
    assert "linhas 8-47" in text and "use read_file" in text
    assert edited_snippet(before, before) == ""
    assert "linhas 1-1" in edited_snippet("", "novo\n")


def test_plan_checklist_is_kept_in_prompt_and_guards_finish(project):
    events = []
    chat = scripted(
        {"thought": "", "action": "update_plan", "plan": ["[ ] ler calc.py", "[ ] corrigir soma"]},
        {"thought": "", "action": "read_file", "path": "calc.py"},
        {"thought": "", "action": "finish", "summary": "pronto"},
        {"thought": "", "action": "update_plan", "plan": ["[x] ler calc.py", "✓ corrigir soma"]},
        {"thought": "", "action": "finish", "summary": "pronto"},
    )
    result = AgentSession(chat, Overlay(project),
                          on_event=lambda e: events.append(e) if e["type"] == "plan" else None).run("x")
    assert result.status == "finished"
    assert "Plano atualizado (0/2" in result.steps[0].observation
    assert "PLANO ATUAL:\n[ ] ler calc.py\n[ ] corrigir soma" in chat.prompts[1]
    assert "pendentes: ler calc.py; corrigir soma" in result.steps[2].observation
    assert "(2/2 concluídas)" in result.steps[3].observation
    assert events[-1]["plan"] == [("ler calc.py", True), ("corrigir soma", True)]


def test_finish_with_pending_plan_is_refused_only_once(project):
    chat = scripted(
        {"thought": "", "action": "update_plan", "plan": ["[ ] algo"]},
        {"thought": "", "action": "finish", "summary": "desisti"},
    )
    result = AgentSession(chat, Overlay(project)).run("x")
    assert result.status == "finished" and result.summary == "desisti"
    assert "Recusado" in result.steps[1].observation


def test_invalid_plan_is_an_observation(project):
    chat = scripted({"thought": "", "action": "update_plan", "plan": []},
                    {"thought": "", "action": "finish", "summary": "ok"})
    result = AgentSession(chat, Overlay(project)).run("x")
    assert result.steps[0].ok is False and "lista" in result.steps[0].observation


def test_old_steps_are_compacted_into_a_digest(project):
    (project / "big.py").write_text("x = 1\n" * 3000)
    events = []
    chat = scripted(
        {"thought": "", "action": "search", "query": "soma"},
        {"thought": "", "action": "edit_file", "path": "calc.py", "old": "nada", "new": "x"},
        {"thought": "", "action": "read_file", "path": "calc.py"},
        {"thought": "", "action": "edit_file", "path": "calc.py", "old": "return a - b", "new": "return a + b"},
        *[{"thought": "", "action": "read_file", "path": "big.py", "start_line": i, "end_line": i + 1500}
          for i in (1, 1501)],
        {"thought": "", "action": "finish", "summary": "ok"},
    )
    session = AgentSession(chat, Overlay(project), context_tokens=4096, max_tokens=1024,
                           on_event=lambda e: events.append(e) if e["type"] == "compacted" else None)
    session.run("x")
    last = chat.prompts[-1]
    assert len(last) <= (4096 - 1024) * 3
    assert "RESUMO DOS PASSOS 1-" in last
    assert "Arquivos já lidos: calc.py" in last and 'Buscas feitas: "soma"' in last
    assert "passo 2 edit_file calc.py: ERRO" in last           # tentativa que falhou
    assert "edições pendentes agora: calc.py" in last
    assert "### Passo 6" in last                               # passo mais recente completo
    assert events and events[-1]["steps"] >= 4


def test_empty_old_appends_to_the_end(project):
    """Caso real (Qwen 7B): "adicionar uma função" com old vazio entrou em repetição."""
    chat = scripted(
        {"thought": "", "action": "read_file", "path": "calc.py"},
        {"thought": "", "action": "edit_file", "path": "calc.py", "old": "",
         "new": "def media(lista):\n    return sum(lista) / len(lista) if lista else 0\n\n"},
        {"thought": "", "action": "edit_file", "path": "novo.py", "old": "", "new": "x = 1"},
        {"thought": "", "action": "edit_file", "path": "calc.py", "old": "", "new": "  \n"},
        {"thought": "", "action": "finish", "summary": "ok"},
    )
    result = AgentSession(chat, Overlay(project)).run("x")
    contents = {c.path: c.content for c in result.changes}
    assert contents["calc.py"] == ("def add(a, b):\n    return a - b\n\n"
                                   "def media(lista):\n    return sum(lista) / len(lista) if lista else 0\n")
    assert contents["novo.py"] == "x = 1\n"
    assert "4 | def media(lista):" in result.steps[1].observation
    assert result.steps[3].ok is False and "'new'" in result.steps[3].observation


def test_single_huge_step_does_not_break_prompt(project):
    (project / "big.py").write_text("y = 2\n" * 5000)
    chat = scripted({"thought": "", "action": "read_file", "path": "big.py"},
                    {"thought": "", "action": "finish", "summary": "ok"})
    AgentSession(chat, Overlay(project), context_tokens=4096, max_tokens=1024).run("x")
    assert len(chat.prompts) == 2 and len(chat.prompts[1]) <= (4096 - 1024) * 3
    assert "### Passo 1" in chat.prompts[1]


def test_repetition_warning_lets_agent_recover(project):
    chat = scripted(
        {"thought": "", "action": "read_file", "path": "calc.py"},
        {"thought": "", "action": "read_file", "path": "calc.py"},
        {"thought": "", "action": "read_file", "path": "calc.py"},   # avisado, não aborta
        {"thought": "", "action": "edit_file", "path": "calc.py", "old": "a - b", "new": "a + b"},
        {"thought": "", "action": "finish", "summary": "ok"},
    )
    result = AgentSession(chat, Overlay(project)).run("x")
    assert result.status == "finished"
    assert "a + b" in result.diff


def test_edit_keeps_line_break_when_model_drops_it(project):
    (project / "f.py").write_text("def f()\n    return 1\n")
    ov = Overlay(project)
    ov.edit("f.py", "def f()\n", "def f():")
    assert ov.read("f.py") == "def f():\n    return 1\n"


def test_green_mode_refuses_editing_existing_tests(project):
    chat = scripted(
        {"thought": "", "action": "read_file", "path": "tests/test_calc.py"},
        {"thought": "mudar o teste", "action": "edit_file", "path": "tests/test_calc.py",
         "old": "== 4", "new": "== 0"},
        {"thought": "", "action": "write_file", "path": "tests/test_novo.py", "content": "def test_x():\n    assert 1\n"},
        {"thought": "", "action": "edit_file", "path": "tests/test_novo.py", "old": "assert 1", "new": "assert 2"},
        {"thought": "", "action": "finish", "summary": "x"},
    )
    session = AgentSession(chat, Overlay(project), gates_fn=lambda ov: (True, "ok"), green_mode=True)
    result = session.run("x")
    # steps[0] é o run_gates inicial do modo verde
    assert result.steps[2].ok is False and "não pode ser alterado" in result.steps[2].observation
    assert result.steps[3].ok and result.steps[4].ok          # teste novo do próprio agente pode
    assert "tests/test_calc.py" not in {c.path for c in result.changes}


def test_normal_mode_still_edits_tests(project):
    chat = scripted(
        {"thought": "", "action": "read_file", "path": "tests/test_calc.py"},
        {"thought": "", "action": "edit_file", "path": "tests/test_calc.py", "old": "== 4", "new": "== 5"},
        {"thought": "", "action": "finish", "summary": "x"},
    )
    result = AgentSession(chat, Overlay(project)).run("x")
    assert result.steps[1].ok


def test_append_refuses_duplicate_definitions(project):
    ov = Overlay(project)
    with pytest.raises(AgentToolError, match="já define add"):
        ov.edit("calc.py", "", "def add(a, b):\n    return a + b\n")
    assert ov.read("calc.py") == "def add(a, b):\n    return a - b\n"   # nada mudou
    ov.edit("calc.py", "", "def sub(a, b):\n    return a - b\n")          # função nova: ok
    assert "def sub" in ov.read("calc.py")


def test_append_duplicate_check_covers_go_and_js(tmp_path):
    (tmp_path / "a.go").write_text("package a\n\nfunc Greet() string { return \"x\" }\n")
    (tmp_path / "b.js").write_text("function total() {}\n")
    ov = Overlay(tmp_path)
    with pytest.raises(AgentToolError):
        ov.edit("a.go", "", "func Greet() string { return \"y\" }")
    with pytest.raises(AgentToolError):
        ov.edit("b.js", "", "function total() { return 1 }")


def test_run_gates_without_edits_reuses_result_and_is_not_rerun(project):
    calls = []

    def gates(ov):
        calls.append(1)
        return False, "Gates: 1 FAIL"

    chat = scripted({"thought": "", "action": "run_gates"})
    result = AgentSession(chat, Overlay(project), gates_fn=gates, max_steps=10).run("x")
    assert len(calls) == 1                                   # só a primeira rodada executa
    assert "Nada foi editado" in result.steps[1].observation
    assert "Gates: 1 FAIL" in result.steps[1].observation
    assert result.status == "error"                          # repetição sem progresso aborta


def test_run_gates_runs_again_after_an_edit(project):
    calls = []

    def gates(ov):
        calls.append(1)
        return len(calls) > 1, "Gates"

    chat = scripted(
        {"thought": "", "action": "run_gates"},
        {"thought": "", "action": "read_file", "path": "calc.py"},
        {"thought": "", "action": "edit_file", "path": "calc.py", "old": "a - b", "new": "a + b"},
        {"thought": "", "action": "run_gates"},
        {"thought": "", "action": "finish", "summary": "ok"},
    )
    result = AgentSession(chat, Overlay(project), gates_fn=gates).run("x")
    assert len(calls) == 2 and result.status == "finished" and result.gates_green is True


def test_run_gates_repetition_ignores_invented_arguments(project):
    """Caso real (SWE-agent-LM-7B): run_gates com "summary"/"note" diferentes a cada chamada."""
    replies = [{"thought": "", "action": "run_gates", "summary": f"tentativa {i}"} for i in range(8)]
    result = AgentSession(scripted(*replies), Overlay(project), gates_fn=lambda ov: (False, "FAIL"),
                          max_steps=10).run("x")
    assert result.status == "error"
    assert len(result.steps) <= 5                     # antes só abortava quando os argumentos coincidiam


GO_SRC = (
    "package greet\n\nimport (\n\t\"fmt\"\n\t\"strings\"\n)\n\n"
    "func Greet(names []string) string {\n"
    "\treturn fmt.Sprintf(\"Ol\u00e1, %s!\", strings.Join(names, \" e \")\n}\n"
)


def test_ranged_read_is_numbered(tmp_path):
    (tmp_path / "a.go").write_text(GO_SRC)
    out = Overlay(tmp_path).read_for_model("a.go", 8, 9)
    assert out.startswith("[linhas 8-9 de 10]")
    assert "8| func Greet" in out and "9| \treturn fmt.Sprintf" in out


def test_edit_lines_replaces_range_and_keeps_rest(tmp_path):
    (tmp_path / "a.go").write_text(GO_SRC)
    ov = Overlay(tmp_path)
    ov.edit_lines("a.go", 9, 9, '\treturn fmt.Sprintf("Ol\u00e1, %s!", strings.Join(names, " e "))')
    text = ov.read("a.go")
    assert text.count("\n") == GO_SRC.count("\n")                    # mesmas linhas
    assert 'strings.Join(names, " e "))\n}' in text and text.startswith("package greet")
    ov.edit_lines("a.go", 9, 9, "")                                  # new vazio apaga
    assert "Sprintf" not in ov.read("a.go")


def test_edit_lines_rejects_bad_range(tmp_path):
    (tmp_path / "a.go").write_text(GO_SRC)
    ov = Overlay(tmp_path)
    for s, e in ((0, 1), (5, 2), (1, 99)):
        with pytest.raises(AgentToolError, match="inválida"):
            ov.edit_lines("a.go", s, e, "x")
    with pytest.raises(AgentToolError, match="números"):
        ov.edit_lines("a.go", "a", 2, "x")


def test_not_found_old_shows_closest_block_with_line_numbers(tmp_path):
    (tmp_path / "a.go").write_text(GO_SRC)
    ov = Overlay(tmp_path)
    wrong = '\treturn fmt.Sprintf("Ol\u00e1, %s!", string(strings.Join(names, " e ")'   # cópia imprecisa
    with pytest.raises(AgentToolError) as err:
        ov.edit("a.go", wrong, "x")
    msg = str(err.value)
    assert "Trecho mais parecido (linhas 9-9)" in msg and "9| \treturn fmt.Sprintf" in msg
    with pytest.raises(AgentToolError) as err:                          # nada parecido: sem dica
        ov.edit("a.go", "completamente diferente\noutra coisa totalmente", "x")
    assert "Trecho mais parecido" not in str(err.value)


def test_agent_can_fix_with_line_range(tmp_path):
    (tmp_path / "a.go").write_text(GO_SRC)
    chat = scripted(
        {"thought": "", "action": "read_file", "path": "a.go", "start_line": 8, "end_line": 10},
        {"thought": "", "action": "edit_file", "path": "a.go", "start_line": 9, "end_line": 9,
         "new": '\treturn fmt.Sprintf("Ol\u00e1, %s!", strings.Join(names, " e "))'},
        {"thought": "", "action": "finish", "summary": "ok"},
    )
    result = AgentSession(chat, Overlay(tmp_path)).run("x")
    assert result.status == "finished" and result.steps[1].ok
    assert '" e "))' in result.diff
