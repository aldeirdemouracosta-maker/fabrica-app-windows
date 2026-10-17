from app.agent.repo_map import build_repo_map, definitions, _defs_regex


def make(tmp_path):
    (tmp_path / "core.py").write_text(
        "class Motor:\n    def ligar(self):\n        pass\n\ndef helper_unico():\n    return 1\n")
    (tmp_path / "app.py").write_text("from core import Motor, helper_unico\nm = Motor()\nm.ligar()\nhelper_unico()\n")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_core.py").write_text("from core import Motor\ndef test_motor():\n    Motor()\n")
    (tmp_path / "web.js").write_text("export function render(x) {\n  return x;\n}\nclass Tela {}\n")
    return tmp_path


def test_map_ranks_used_code_first_and_shows_signatures(tmp_path):
    m = build_repo_map(make(tmp_path), max_chars=2000)
    assert m.index("core.py:") < m.index("tests/test_core.py:")
    assert "1: class Motor:" in m and "def helper_unico():" in m


def test_map_respects_budget(tmp_path):
    assert len(build_repo_map(make(tmp_path), max_chars=60)) <= 60


def test_regex_fallback_other_languages():
    names = [d.name for d in _defs_regex("export function render(x) {}\nclass Tela {}\nfn main() {}\n")]
    assert names == ["render", "Tela", "main"]


def test_python_definitions_without_tree_sitter(tmp_path, monkeypatch):
    import app.agent.repo_map as rm
    monkeypatch.setattr(rm, "_ts_parser", lambda lang: None)
    p = tmp_path / "x.py"
    p.write_text("async def baixar():\n    pass\n")
    assert [d.name for d in definitions(p, p.read_text())] == ["baixar"]


def test_agent_prompt_contains_map(tmp_path):
    import json
    from app.agent.overlay import Overlay
    from app.agent.session import AgentSession
    make(tmp_path)
    prompts = []
    chat = lambda p: (prompts.append(p), json.dumps({"thought": "", "action": "finish", "summary": "ok"}))[1]
    AgentSession(chat, Overlay(tmp_path)).run("x")
    assert "MAPA DO CÓDIGO" in prompts[0] and "class Motor" in prompts[0]
