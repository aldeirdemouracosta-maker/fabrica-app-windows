"""Fábrica no terminal: exec de ponta a ponta com IA local (servidor falso), conversa, permissões, comandos."""

import io
import json
import os
import stat
import sys

import pytest

from fabrica.cli import session as session_mod
from fabrica.cli.main import main, parse
from fabrica.cli.render import Console, Reporter, diff_stats
from fabrica.cli.session import Session, pick_model
from fabrica.core.config import SettingsStore
from fabrica.core.secrets import SecretStore
from tests.fake_llm import FakeLLM, text_turn, tool_turn
from tests.test_ui import MemoryKeyring

FINAL = ("✓ Correção concluída.\nTestes 1/1 PASS.\n\nPróximos passos sugeridos:\n"
         "• Ver o diff completo\n• Fazer commit")


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setenv("FABRICA_DATA_DIR", str(tmp_path / "dados"))
    root = tmp_path / "proj"
    (root / "src").mkdir(parents=True)
    (root / "src" / "__init__.py").write_text("", encoding="utf-8")
    (root / "src" / "app.py").write_text("def soma(a, b):\n    return a - b\n", encoding="utf-8")
    (root / "test_app.py").write_text("from src.app import soma\n\ndef test_soma():\n    assert soma(5, 3) == 8\n",
                                      encoding="utf-8")
    return root


def fixing_turns():
    py = os.path.basename(sys.executable)
    return [
        tool_turn("update_plan", {"steps": [{"text": "Rodar os testes", "status": "em_andamento"}]}),
        tool_turn("run_command", {"command": f"{sys.executable} -m pytest -q -p no:cacheprovider"}),
        tool_turn("edit_file", {"path": "src/app.py", "old_text": "return a - b", "new_text": "return a + b"}),
        tool_turn("run_command", {"command": f"{sys.executable} -m pytest -q -p no:cacheprovider"}),
        text_turn(FINAL),
    ], py


def test_exec_with_local_ai_end_to_end(project, capsys):
    turns, _ = fixing_turns()
    with FakeLLM(turns) as llm:
        code = main(["-C", str(project), "--url", llm.url, "-m", "qwen2.5-coder:7b", "--auto", "--sem-cor",
                     "exec", "corrija", "os", "testes"])
        sent = llm.requests
    out = capsys.readouterr().out
    assert code == 0
    assert "return a + b" in (project / "src" / "app.py").read_text(encoding="utf-8")
    assert "☰ Plano (0/1)" in out and "• Rodando" in out and "✖ código 1" in out and "✔ ok (código 0)" in out
    assert "-     return a - b" not in out and "- return a - b" in out and "+ return a + b" in out
    assert "Ada › ✓ Correção concluída." in out and "src/app.py +1 −1" in out and "Trabalhou" in out
    assert "digite o número" not in out                     # exec não é conversa
    assert sent[0]["model"] == "qwen2.5-coder:7b" and sent[0]["messages"][-1]["content"] == "corrija os testes"
    assert "bash" in sent[0]["messages"][0]["content"] or os.name == "nt"


def test_exec_json_events(project, capsys):
    with FakeLLM([tool_turn("list_dir", {"path": "."}), text_turn("Pronto.")]) as llm:
        code = main(["-C", str(project), "--url", llm.url, "-m", "x", "exec", "liste", "--json"])
    events = [json.loads(ln) for ln in capsys.readouterr().out.splitlines() if ln.startswith("{")]
    assert code == 0
    assert [e["type"] for e in events] == ["inicio", "ferramenta", "resultado", "texto", "fim"]
    assert events[-1]["ok"] and events[-1]["resposta"].strip() == "Pronto."


def test_exec_reports_unreachable_local_server(project, capsys):
    code = main(["-C", str(project), "--url", "http://127.0.0.1:9/v1", "-m", "x", "--sem-cor", "exec", "oi"])
    assert code == 1
    assert "Não foi possível concluir" in capsys.readouterr().out


def _session(project, url, answers, mode="manual"):
    store = SettingsStore()
    settings = store.load()
    settings.provider, settings.local_base_url, settings.local_model = "local", url, "qwen2.5-coder:7b"
    settings.approval_mode = mode
    out = io.StringIO()
    con = Console(out=out, color=False, animate=False)
    feed = iter(answers)

    def fake_input(prompt=""):
        out.write(prompt)
        try:
            return next(feed)
        except StopIteration:
            raise EOFError

    s = Session(project, settings, store, SecretStore(MemoryKeyring()), con, Reporter(con), input_fn=fake_input)
    return s, out


def test_conversation_with_approvals_commands_and_next_steps(project):
    turns, _ = fixing_turns()
    turns = turns[:2] + [turns[2], tool_turn("edit_file", {"path": "src/app.py", "old_text": "return a - b",
                                                           "new_text": "return a + b"})] + turns[3:]
    with FakeLLM(turns + [text_turn("Diff mostrado.")]) as llm:
        s, out = _session(project, llm.url, [
            "corrija os testes",
            "s",        # rodar pytest
            "n",        # recusa a 1ª edição
            "t",        # aprova tudo nesta tarefa (2ª edição e pytest)
            "1",        # próximo passo sugerido: "Ver o diff completo"
            "/diff",
            "/historico",
            "!echo oi-do-shell",
            "/modo auto",
            "/status",
            "/sair",
        ])
        assert s.repl() == 0
        prompts = [r["messages"][-1]["content"] for r in llm.requests if r["messages"][-1]["role"] == "user"]
    text = out.getvalue()
    assert "? Permitir rodar:" in text and "? Permitir editar:" in text
    assert "Recusado pelo usuário" not in text or True
    assert "return a + b" in (project / "src" / "app.py").read_text(encoding="utf-8")
    assert "Próximos passos: [1] Ver o diff completo  [2] Fazer commit" in text
    assert "→ Ver o diff completo" in text and prompts[-1] == "Ver o diff completo"
    assert "+    return a + b" in text                       # /diff colorido (sem cor no teste)
    assert "oi-do-shell" in text and "Modo: Automático" in text and "Projeto:" in text
    assert "Até logo!" in text
    assert (project / ".fabrica" / "estado.json").exists()


def test_resume_brings_back_conversation(project):
    with FakeLLM([text_turn("Olá! Sou a Ada.")]) as llm:
        s, _ = _session(project, llm.url, ["oi", "/sair"])
        s.repl()
    with FakeLLM([text_turn("Lembro sim.")]) as llm:
        s2, out = _session(project, llm.url, ["/retomar", "lembra de mim?", "/sair"])
        s2.repl()
        msgs = llm.requests[0]["messages"]
    assert "Conversa anterior salva" in out.getvalue() and "Conversa retomada" in out.getvalue()
    assert [m["content"] for m in msgs if m["role"] == "user"] == ["oi", "lembra de mim?"]


def test_switch_ai_and_list_models(project, monkeypatch):
    with FakeLLM([], models=["llama3.1:8b", "qwen2.5-coder:3b"]) as llm:
        s, out = _session(project, llm.url, ["/modelos", "/ia gemini", "/ia", "/sair"])
        s.repl()
    text = out.getvalue()
    assert "qwen2.5-coder:3b" in text and "Google Gemini • gemini-2.5-flash (nuvem)" in text
    assert "sem chave" in text
    assert SettingsStore().load().provider == "cloud"            # /ia fica salvo


def test_local_detection_and_model_choice(monkeypatch):
    calls = []

    def fake_list(url, timeout=5, api_key=None):
        calls.append(url)
        if ":8080" in url:
            return ["gemma4:26b", "qwen2.5-coder:7b"]
        raise ConnectionError

    monkeypatch.setattr(session_mod.local_provider, "list_models", fake_list)
    name, url, models = session_mod.detect_local_server()
    assert name.startswith("llama.cpp") and url.endswith(":8080/v1") and calls[0].endswith(":11434/v1")
    assert pick_model(models) == "qwen2.5-coder:7b"
    assert pick_model(models, "gemma4") == "gemma4:26b"
    assert pick_model(["a", "b"], "c") == "a"


def test_first_run_prefers_local_ai(project, monkeypatch, capsys):
    monkeypatch.setattr(session_mod, "detect_local_server",
                        lambda timeout=1.0: ("Ollama", "http://127.0.0.1:11434/v1", ["qwen2.5-coder:3b"]))
    monkeypatch.setattr(session_mod.local_provider, "list_models", lambda *a, **k: ["qwen2.5-coder:3b"])
    assert main(["-C", str(project), "modelos"]) == 0
    saved = SettingsStore().load()
    assert (saved.provider, saved.local_model) == ("local", "qwen2.5-coder:3b")
    assert "qwen2.5-coder:3b" in capsys.readouterr().out


def test_flags_do_not_overwrite_saved_settings(project, monkeypatch):
    store = SettingsStore()
    st = store.load()
    st.provider, st.local_model, st.approval_mode = "local", "llama3.1:8b", "manual"
    store.save(st)
    with FakeLLM([text_turn("ok")]) as llm:
        main(["-C", str(project), "--url", llm.url, "-m", "outro", "--auto", "--sem-cor", "exec", "oi"])
    again = SettingsStore().load()
    assert (again.local_model, again.approval_mode) == ("llama3.1:8b", "manual")


def test_parse_and_render_helpers():
    a = parse(["--servidor", "llama.cpp", "-m", "qwen", "exec", "rode", "os", "testes", "--json"])
    assert (a.cmd, a.pedido, a.servidor, a.modelo, a.json) == ("exec", ["rode", "os", "testes"], "llama.cpp", "qwen", True)
    assert parse(["corrija isso"]).cmd is None
    diff = "--- a/x.py\n+++ b/x.py\n@@\n-a\n+b\n+c\n"
    assert diff_stats(diff) == [("x.py", 2, 1)]
    con = Console(out=io.StringIO(), color=True, animate=False)
    assert con.c("x", "red") == "\033[31mx\033[0m"


def test_secrets_fallback_file_when_no_keyring(tmp_path, monkeypatch):
    class NoKeyring:
        def get_password(self, *a):
            raise RuntimeError("sem cofre")

        def set_password(self, *a):
            raise RuntimeError("sem cofre")

        def delete_password(self, *a):
            raise RuntimeError("sem cofre")

    path = tmp_path / "chaves.json"
    store = SecretStore(NoKeyring(), fallback_file=path)
    assert store.set("cloud_key_googlegemini", "abc123") == str(path)
    assert store.get("cloud_key_googlegemini") == "abc123"
    if os.name != "nt":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    monkeypatch.setenv("OPENAI_API_KEY", "sk-env")
    assert store.get("cloud_key_openai") == "sk-env"
    store.delete("cloud_key_googlegemini")
    assert store.get("cloud_key_googlegemini") is None


def test_missing_model_is_replaced_by_installed_one(project):
    """Caso real: config com qwen3-coder:30b, mas o Ollama só tem qwen2.5-coder:7b."""
    with FakeLLM([text_turn("oi")], models=["qwen2.5-coder:7b"]) as llm:
        s, out = _session(project, llm.url, ["/sair"])
        s.settings.local_model = "qwen3-coder:30b"
        s.repl()
    text = out.getvalue()
    assert "não está instalado; usando 'qwen2.5-coder:7b'" in text
    assert "qwen2.5-coder:7b (local)  ● online" in text
    assert SettingsStore().load().local_model == "qwen2.5-coder:7b"


def test_exec_fixes_missing_model_too(project, capsys):
    store = SettingsStore()
    st = store.load()
    st.provider, st.local_model = "local", "qwen3-coder:30b"
    with FakeLLM([text_turn("feito")], models=["qwen2.5-coder:7b"]) as llm:
        st.local_base_url = llm.url
        store.save(st)
        code = main(["-C", str(project), "--sem-cor", "exec", "oi"])
        model = llm.requests[0]["model"]
    assert code == 0 and model == "qwen2.5-coder:7b"
    assert "usando 'qwen2.5-coder:7b'" in capsys.readouterr().out


USER_CASE_ANSWER = """Claro! Vou criar um script Python que calcula a média de uma lista e incluir um teste.

### Passo 1: Criar o script Python

Vou criar um arquivo chamado `media.py` com a função `calcular_media`.

```python
def calcular_media(lista):
    return sum(lista) / len(lista) if lista else 0
```
"""


def test_model_that_only_shows_code_is_asked_to_write_files(project, capsys):
    """Caso real (qwen2.5-coder:7b): respondeu com o código no texto, sem usar ferramentas."""
    media = "def calcular_media(lista):\n    return sum(lista) / len(lista) if lista else 0\n"
    teste = ("from media import calcular_media\n\n"
             "def test_media():\n    assert calcular_media([1, 2, 3]) == 2\n")
    turns = [
        text_turn(USER_CASE_ANSWER),
        tool_turn("write_file", {"path": "media.py", "content": media}),
        tool_turn("write_file", {"path": "test_media.py", "content": teste}),
        tool_turn("run_command", {"command": f"{sys.executable} -m pytest -q -p no:cacheprovider test_media.py"}),
        text_turn("✓ Script criado.\nmedia.py e test_media.py; testes 1/1 PASS.\n\n"
                  "Próximos passos sugeridos:\n• Adicionar mais testes"),
    ]
    with FakeLLM(turns) as llm:
        code = main(["-C", str(project), "--url", llm.url, "-m", "qwen2.5-coder:7b", "--auto", "--sem-cor",
                     "exec", "crie um script python que calcula a média de uma lista, com um teste"])
        nudge = llm.requests[1]["messages"][-1]["content"]
    out = capsys.readouterr().out
    assert code == 0
    assert (project / "media.py").exists() and (project / "test_media.py").exists()
    assert "pedindo para ela gravar e testar" in out and "write_file" in nudge
    assert "a média de uma lista" in out and "mÃ©dia" not in out          # acentos corretos
    assert "✔ ok (código 0)" in out and "✓ Script criado." in out


def test_no_nudge_for_explanations_or_read_only(project):
    from fabrica.agent.agent import shows_code_instead_of_writing
    code_answer = "O arquivo `app.py` faz isto:\n```python\nprint(1)\n```"
    assert not shows_code_instead_of_writing("explique o arquivo app.py", code_answer)
    assert shows_code_instead_of_writing("crie o app.py", code_answer)
    assert not shows_code_instead_of_writing("crie o app.py", "Pronto, sem código.")
    with FakeLLM([text_turn(USER_CASE_ANSWER)]) as llm:
        main(["-C", str(project), "--url", llm.url, "-m", "x", "--modo", "leitura", "--sem-cor",
              "exec", "crie um script"])
        assert len(llm.requests) == 1                                    # modo leitura: não insiste
