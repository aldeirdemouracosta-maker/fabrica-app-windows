from pathlib import Path

from app.agent.service import EngineeringAgent
from app.memory.store import ProjectMemory
from app.skills.library import SkillLibrary, DEFENSIVE_NOTICE, default_dir


class FakeAI:
    def __init__(self, reply="ok"):
        self.reply, self.prompts = reply, []

    def chat(self, prompt, task="chat"):
        self.prompts.append(prompt)
        return self.reply


def make_skill(root: Path, name: str, desc: str, body: str):
    d = root / name
    d.mkdir(parents=True)
    (d / "SKILL.md").write_text(f"---\nname: {name}\ndescription: {desc}\n---\n{body}", encoding="utf-8")


def test_bundled_skills_load_with_attribution():
    lib = SkillLibrary()
    assert {"hunt-sqli", "hunt-lfi", "hunt-ssti"} <= set(lib.skills())
    assert (default_dir() / "NOTICE.md").is_file()


def test_select_by_keyword_and_no_match(tmp_path):
    make_skill(tmp_path, "hunt-sqli", "sql", "corpo sqli")
    lib = SkillLibrary(tmp_path)
    assert [s.name for s in lib.select("revise a query SQL do login")] == ["hunt-sqli"]
    assert lib.select("mude a cor do botão") == []


def test_render_truncates_and_adds_defensive_notice(tmp_path):
    make_skill(tmp_path, "hunt-sqli", "sql", "a" * 100 + "\n\n" + "b" * 9000)
    lib = SkillLibrary(tmp_path)
    out = lib.render(lib.select("sql"), max_chars_each=1000)
    assert DEFENSIVE_NOTICE in out and "truncada" in out and len(out) < 1500


def test_memory_redacts_dedupes_and_recalls(tmp_path):
    m = ProjectMemory(tmp_path)
    assert m.add("finding", "api_key=ABCDEFGH12345678 vazou em config.py")
    assert not m.add("finding", "api_key=ABCDEFGH12345678 vazou em config.py")
    raw = m.file.read_text(encoding="utf-8")
    assert "ABCDEFGH12345678" not in raw and "[REDACTED]" in raw
    m.add("decision", "login usa hash bcrypt")
    assert [n["kind"] for n in m.recall("como funciona o login?")] == ["decision"]
    assert m.recall("tema escuro") == []


def test_agent_default_prompt_unchanged(tmp_path):
    (tmp_path / "a.py").write_text("print(1)\n", encoding="utf-8")
    ai = FakeAI()
    EngineeringAgent(ai).analyze(tmp_path, "revise a query SQL")
    assert "SKILL:" not in ai.prompts[0] and "MEMÓRIA" not in ai.prompts[0]
    assert not (tmp_path / ".fabrica").exists()


def test_agent_injects_skills_and_memory_when_enabled(tmp_path):
    (tmp_path / "a.py").write_text("print(1)\n", encoding="utf-8")
    ProjectMemory(tmp_path).add("note", "a query SQL de login usa f-string")
    ai = FakeAI('{"summary":"corrige sql","changes":[{"path":"a.py","content":"print(2)\\n"}]}')
    agent = EngineeringAgent(ai, skills=SkillLibrary(), use_memory=True)
    agent.propose(tmp_path, "corrija a query SQL do login")
    p = ai.prompts[0]
    assert "SKILL: hunt-sqli" in p and "f-string" in p
    assert any("corrige sql" in n["text"] for n in ProjectMemory(tmp_path).recall("query SQL login"))


def test_windows_spec_bundles_knowledge_folder():
    """O .exe empacotado lê skills de sys._MEIPASS/knowledge; o .spec precisa incluir a pasta."""
    spec = (Path(__file__).resolve().parents[1] / "packaging" / "windows" / "Fabrica-App.spec").read_text(encoding="utf-8")
    assert "'knowledge'), 'knowledge')" in spec
