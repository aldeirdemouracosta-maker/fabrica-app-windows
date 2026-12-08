import pytest

from app.automation.intents import detect_intent
from app.automation.report import QueueEntry, write_report
from app.automation.settings import AutomationStore


@pytest.mark.parametrize("text,kind", [
    ("roda os testes", "run_tests"),
    ("Execute os gates do projeto", "run_tests"),
    ("desfaz", "undo"),
    ("desfaça a última mudança", "undo"),
    ("aplica", "apply"),
    ("pode aplicar", "apply"),
    ("descarta", "reject"),
    ("analisa o projeto", "analyze"),
    ("crie o AGENTS.md", "init"),
    ("corrija os testes", "fix_tests"),
    ("faça os testes passarem", "fix_tests"),
    ("conserta os gates", "fix_tests"),
    ("Corrija o erro de login no cadastro", "objective"),
    ("adicione validação de e-mail no formulário", "objective"),
    ("Refatore calc.py para usar funções puras", "objective"),
    ("oi", "chat"),
    ("o que faz este projeto?", "chat"),
    ("adicione", "chat"),                       # curto demais para ser objetivo
    ("como eu adiciono testes?", "chat"),
])
def test_intents(text, kind):
    assert detect_intent(text).kind == kind


def test_settings_default_automatic_and_roundtrip(tmp_path):
    store = AutomationStore(tmp_path / "automation.json")
    s = store.load()
    assert s.level == "automatico" and s.automatic and s.ask_before_start
    s.level, s.on_save_autofix, s.max_steps = "sugerir", False, 999
    store.save(s)
    back = store.load()
    assert back.level == "sugerir" and back.on_save_autofix is False and back.max_steps == 60
    (tmp_path / "automation.json").write_text('{"level": "x", "desconhecido": 1}')
    assert store.load().level == "automatico"


def test_queue_report(tmp_path):
    path = write_report(tmp_path, [QueueEntry("adicionar media", "aplicado", "ok", ["calc.py"], "3/3", 12),
                                   QueueEntry("outra", "falhou", "erro")], "Automático")
    text = path.read_text()
    assert path.parent == tmp_path / ".fabrica" / "relatorios"
    assert "1 de 2 tarefas" in text and "calc.py" in text and "**falhou**" in text
