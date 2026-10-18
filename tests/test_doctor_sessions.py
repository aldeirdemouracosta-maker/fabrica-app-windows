from types import SimpleNamespace

from app.agent.session import AgentStep, AgentResult
from app.agent.sessions_log import save_session, list_sessions, to_markdown, resume_goal
from app.system.doctor import run_doctor, format_checks


class FakeRouter:
    def __init__(self, online, ctx=16384):
        self.online, self.ctx = online, ctx

    def resolved_target(self, task):
        return SimpleNamespace(name="llama.cpp", base_url="http://127.0.0.1:8080/v1"), "auto"

    def health(self, task):
        return self.online

    def _resolve_model(self, p, m):
        return "qwen2.5-coder-7b.gguf"

    def context_budget(self, task):
        return self.ctx, 4096


def test_doctor_reports_server_and_context(tmp_path):
    ok = format_checks(run_doctor(FakeRouter(True), tmp_path, tmp_path))
    assert "✓ Servidor de IA" in ok and "qwen2.5-coder-7b.gguf" in ok
    small = format_checks(run_doctor(FakeRouter(True, ctx=4096)))
    assert "⚠ Contexto" in small and "-c 16384" in small
    off = format_checks(run_doctor(FakeRouter(False)))
    assert "✖ Servidor de IA" in off and "llama-server" in off


def test_sessions_save_list_export_resume(tmp_path):
    steps = [AgentStep(1, "ver", "read_file", {"path": "a.py"}, "conteúdo", True),
             AgentStep(2, "", "run_gates", {}, "token=abcdefghijklmnop1234", False)]
    res = AgentResult("max_steps", "parou", steps, diff="--- a\n+++ b\n", changes=[], gates_green=False)
    save_session(tmp_path, "corrigir testes", True, res)
    [s] = list_sessions(tmp_path)
    assert s["goal"] == "corrigir testes" and s["green_mode"] is True
    md = to_markdown(s)
    assert "abcdefghijklmnop1234" not in md and "limite de passos" in md
    goal = resume_goal(s)
    assert goal.startswith("corrigir testes") and "read_file" in goal and "CONTINUAÇÃO" in goal


def test_doctor_explains_apparmor_block(monkeypatch):
    import app.sandbox.network as net
    import app.system.doctor as doctor
    monkeypatch.setattr(net, "network_isolation_prefix", lambda refresh=False: None)
    monkeypatch.setattr(net, "apparmor_blocks_userns", lambda: True)
    monkeypatch.setattr(doctor.shutil, "which", lambda name: f"/usr/bin/{name}")
    text = format_checks(run_doctor(FakeRouter(True)))
    assert "AppArmor" in text and "profile bwrap /usr/bin/bwrap" in text
    assert "apparmor_parser -r /etc/apparmor.d/bwrap" in text
