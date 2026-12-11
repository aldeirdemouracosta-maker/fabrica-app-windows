"""Proteções da proposta da IA: esquema, escopo, pré-validação na cópia e liberação.

Aqui a IA é simulada de propósito: o que se mede é a PROTEÇÃO do Fábrica (rejeitar, bloquear,
reverter), não a capacidade de um modelo de corrigir bugs.
"""
import hashlib
import json
from pathlib import Path

import pytest

from app.agent.proposal import ProposalError, PROPOSAL_SCHEMA
from app.agent.safety import (
    ProposalBlocked, ProposalPolicy, STATE_INVALID, STATE_READY, STATE_TESTS_FAILED,
    TESTS_NOT_VERIFIED, TESTS_PASSED,
)
from app.agent.service import EngineeringAgent
from app.cli import TerminalApp

BILLING_OLD = "def cents(v):\n    return int(float(v) * 100)\n"
BILLING_OK = "def cents(v):\n    return round(float(v) * 100)\n"
TEST_BILLING = (
    "from agenda.billing import cents\n\n"
    "def test_cents():\n    assert cents('1.15') == 115\n"
)


class FakeAI:
    """Modelo de mentira: devolve respostas prontas e registra o que recebeu."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.calls = []

    def chat(self, prompt, task="chat", schema=None, on_token=None):
        self.calls.append({"prompt": prompt, "task": task, "schema": schema})
        # sem resposta nova, repete a última (a rodada de correção refaz o mesmo erro)
        return self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]


def reply(*changes, summary="corrige"):
    return json.dumps({"summary": summary, "changes": [
        {"path": p, "reason": "r", "content": c} for p, c in changes]})


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "agenda_proj"
    (root / "agenda").mkdir(parents=True)
    (root / "tests").mkdir()
    (root / "agenda" / "__init__.py").write_text("", encoding="utf-8")
    (root / "agenda" / "billing.py").write_text(BILLING_OLD, encoding="utf-8")
    (root / "agenda" / "slots.py").write_text("X = 1\n", encoding="utf-8")
    (root / "tests" / "test_billing.py").write_text(TEST_BILLING, encoding="utf-8")
    return root


def snapshot(root):
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file() and "__pycache__" not in p.parts
            and ".pytest_cache" not in p.parts}


def agent_with(*answers, **policy):
    ai = FakeAI(*answers)
    return EngineeringAgent(ai, policy=ProposalPolicy(**policy)), ai


# ---------- 1. saída estruturada ----------

def test_schema_is_required_and_invalid_json_gets_one_retry_then_clear_error(project):
    before = snapshot(project)
    agent, ai = agent_with("isto não é json", "{ainda quebrado")
    with pytest.raises(ProposalError, match="2 tentativas"):
        agent.propose(project, "corrija", policy=ProposalPolicy())
    assert len(ai.calls) == 2                       # no máximo UMA nova tentativa
    assert all(c["schema"] == PROPOSAL_SCHEMA for c in ai.calls)
    assert "REJEITADA" in ai.calls[1]["prompt"]     # a segunda tentativa diz o erro
    assert snapshot(project) == before
    assert not (project / ".fabrica").exists()


def test_retry_can_recover_but_a_received_answer_is_not_a_valid_proposal(project):
    agent, ai = agent_with("{quebrado", reply(("agenda/billing.py", BILLING_OK)))
    proposal = agent.propose(project, "corrija")
    assert len(ai.calls) == 2
    assert proposal.report.state == STATE_READY


@pytest.mark.parametrize("bad", [
    {"summary": "x", "changes": []},
    {"summary": "x", "changes": [{"path": "a.py", "reason": "r"}]},          # sem content
    {"summary": "x", "changes": [{"path": "a.py", "content": 5, "reason": ""}]},
    {"summary": "x", "changes": ["agenda/billing.py"]},
    {"summary": "x", "changes": [{"path": "a.py", "content": "", "reason": ""},
                                 {"path": "a.py", "content": "", "reason": ""}]},
])
def test_malformed_proposals_are_rejected_not_silently_trimmed(project, bad):
    agent, _ = agent_with(json.dumps(bad), json.dumps(bad))
    with pytest.raises(ProposalError):
        agent.propose(project, "corrija")


# ---------- 2. escopo ----------

def test_out_of_scope_proposal_is_rejected_whole_and_nothing_is_written(project):
    before = snapshot(project)
    agent, _ = agent_with(reply(("agenda/billing.py", BILLING_OK), ("agenda/slots.py", "X = 2\n")),
                          allowed_files=("agenda/billing.py",))
    proposal = agent.propose(project, "só a cobrança")
    report = proposal.report
    assert report.state == STATE_INVALID and not report.can_apply
    assert any("agenda/slots.py" in p for p in report.scope_problems)
    with pytest.raises(ProposalBlocked):
        agent.apply(project, proposal)
    assert snapshot(project) == before          # nem a parte permitida foi aplicada
    assert not (project / ".fabrica").exists()


def test_model_only_sees_allowed_files(project):
    agent, ai = agent_with(reply(("agenda/billing.py", BILLING_OK)),
                           allowed_files=("agenda/billing.py",))
    agent.propose(project, "só a cobrança")
    prompt = ai.calls[0]["prompt"]
    assert "FILE: agenda/billing.py" in prompt and "FILE: agenda/slots.py" not in prompt
    assert "FILE: tests/test_billing.py" not in prompt


@pytest.mark.parametrize("path", [
    "tests/test_billing.py", "tests/conftest.py", "agenda/test_extra.py",
    ".fabrica/verify.json", "../fora.py", "/tmp/abs.py",
])
def test_evaluation_suite_and_unsafe_paths_are_refused(project, path):
    before = snapshot(project)
    agent, _ = agent_with(reply((path, "x = 1\n")))
    proposal = agent.propose(project, "corrija")
    assert proposal.report.state == STATE_INVALID
    assert snapshot(project) == before


def test_file_count_and_size_limits(project):
    agent, _ = agent_with(reply(("a.py", "1\n"), ("b.py", "1\n"), ("c.py", "1\n")), max_files=2)
    assert any("limite" in p for p in agent.propose(project, "x").report.scope_problems)
    agent, _ = agent_with(reply(("big.py", "x = 1\n" + "# " + "a" * 500 + "\n")), max_file_bytes=100)
    assert any("excede" in p for p in agent.propose(project, "x").report.scope_problems)


# ---------- 3. pré-validação na cópia ----------

def test_python_syntax_error_is_invalid_and_tests_never_run(project):
    before = snapshot(project)
    agent, _ = agent_with(reply(("agenda/billing.py", "def cents(v:\n    return 1\n")))
    report = agent.propose(project, "corrija").report
    assert report.state == STATE_INVALID and report.test_runs == []
    assert any("sintaxe" in p for p in report.syntax_problems)
    assert snapshot(project) == before


def test_regression_in_tests_blocks_apply_and_leaves_original_untouched(project):
    before = snapshot(project)
    agent, _ = agent_with(reply(("agenda/billing.py", "def cents(v):\n    return 0\n")))
    proposal = agent.propose(project, "corrija")
    report = proposal.report
    assert report.state == STATE_TESTS_FAILED and not report.can_apply
    assert report.test_runs and report.test_runs[0].status == "FAIL"
    with pytest.raises(ProposalBlocked, match="testes falharam"):
        agent.apply(project, proposal)
    assert snapshot(project) == before


def test_valid_proposal_passes_tests_in_copy_and_can_be_applied_and_rolled_back(project):
    before = snapshot(project)
    agent, _ = agent_with(reply(("agenda/billing.py", BILLING_OK)))
    proposal = agent.propose(project, "corrija")
    assert proposal.report.state == STATE_READY and proposal.report.tests == TESTS_PASSED
    assert snapshot(project) == before          # verificar não altera o original
    tx = agent.apply(project, proposal)
    assert (project / "agenda" / "billing.py").read_text() == BILLING_OK
    agent.rollback(project, tx)
    assert (project / "agenda" / "billing.py").read_text() == BILLING_OLD
    after = {k: v for k, v in snapshot(project).items() if not k.startswith(".fabrica/")}
    assert after == before


def test_no_configured_tests_is_not_verified_never_approved(tmp_path):
    root = tmp_path / "semtestes"
    root.mkdir()
    (root / "m.py").write_text("x = 1\n", encoding="utf-8")
    agent, _ = agent_with(reply(("m.py", "x = 2\n")))
    report = agent.propose(root, "troque").report
    assert report.tests == TESTS_NOT_VERIFIED and report.state == STATE_READY
    assert "não verificado" in report.describe() and "aprovados" not in report.describe()
    agent, _ = agent_with(reply(("m.py", "x = 2\n")), require_tests=True)
    strict = agent.propose(root, "troque").report
    assert strict.state == STATE_TESTS_FAILED and not strict.can_apply


def test_test_timeout_fails_and_original_is_untouched(project):
    before = snapshot(project)
    (project / ".fabrica").mkdir()
    (project / ".fabrica" / "verify.json").write_text(json.dumps(
        {"commands": [["python3", "-c", "import time; time.sleep(30)"]], "timeout_s": 1}), encoding="utf-8")
    before = snapshot(project)
    agent, _ = agent_with(reply(("agenda/billing.py", BILLING_OK)))
    report = agent.propose(project, "corrija").report
    assert report.test_runs[0].status == "TIMEOUT"
    assert report.state == STATE_TESTS_FAILED and not report.can_apply
    assert snapshot(project) == before


def test_only_user_approved_commands_run_never_model_suggestions(project):
    marker = project.parent / "executou.txt"
    evil = f"import pathlib; pathlib.Path({str(marker)!r}).write_text('x')\n"
    # o modelo tenta (a) rodar código "de teste" novo e (b) trocar a lista de comandos aprovados
    agent, _ = agent_with(reply(("agenda/run_me.py", evil), (".fabrica/verify.json", '{"commands": [["touch","x"]]}')))
    report = agent.propose(project, "corrija").report
    assert report.state == STATE_INVALID and not marker.exists()
    assert not (project / ".fabrica" / "verify.json").exists()


# ---------- 4. liberação pelo terminal real ----------

def make_terminal(tmp_path, project, ai, answer="s"):
    term = TerminalApp(tmp_path / "home", project, input_fn=lambda _: answer)
    term.agent = EngineeringAgent(ai)
    return term


def test_terminal_flow_validate_diff_approve_apply_rollback_with_hashes(tmp_path, project, capsys):
    term = make_terminal(tmp_path, project, FakeAI(reply(("agenda/billing.py", BILLING_OK))))
    target = project / "agenda" / "billing.py"
    h0 = hashlib.sha256(target.read_bytes()).hexdigest()
    term.execute("/propor --arquivos agenda/billing.py corrija a cobrança")
    out = capsys.readouterr().out
    assert "modelo respondeu" in out and "pronta para aprovação" in out
    assert "testes (na cópia, sem rede): aprovados" in out
    assert "-    return int(float(v) * 100)" in out          # diff mostrado antes de aprovar
    assert hashlib.sha256(target.read_bytes()).hexdigest() == h0
    term.execute("/aplicar")
    assert target.read_text() == BILLING_OK and term.last_transaction
    term.execute("/rollback")
    assert hashlib.sha256(target.read_bytes()).hexdigest() == h0   # rollback restaurou o original


def test_terminal_blocks_apply_for_invalid_or_failing_and_keeps_files(tmp_path, project, capsys):
    before = snapshot(project)
    for bad in (reply(("agenda/billing.py", "def (:\n")),                 # sintaxe
                reply(("agenda/billing.py", "def cents(v):\n    return 0\n")),   # regressão
                reply(("agenda/slots.py", "X = 2\n"))):                       # fora do escopo
        term = make_terminal(tmp_path, project, FakeAI(bad))
        term.execute("/propor --arquivos agenda/billing.py corrija")
        out = capsys.readouterr().out
        assert "BLOQUEADO" in out and "pronta para aprovação" not in out
        with pytest.raises(RuntimeError, match="bloqueado"):
            term.execute("/aplicar")
        assert snapshot(project) == before
    assert not (project / ".fabrica" / "transactions").exists()


def test_terminal_rechecks_original_changed_since_review(tmp_path, project):
    term = make_terminal(tmp_path, project, FakeAI(reply(("agenda/billing.py", BILLING_OK))))
    term.execute("/propor corrija")
    target = project / "agenda" / "billing.py"
    target.write_text("# mudou depois da revisão\n" + BILLING_OLD, encoding="utf-8")
    changed = target.read_bytes()
    with pytest.raises(RuntimeError, match="alterados desde"):
        term.execute("/aplicar")
    assert target.read_bytes() == changed
    # mesmo sem o guarda do terminal, o agente também recusa (defesa em profundidade)
    with pytest.raises(ProposalBlocked, match="mudou desde a revisão"):
        term.agent.apply(project, term.pending)


def test_declining_confirmation_changes_nothing(tmp_path, project):
    before = snapshot(project)
    term = make_terminal(tmp_path, project, FakeAI(reply(("agenda/billing.py", BILLING_OK))), answer="n")
    term.execute("/propor corrija")
    term.execute("/aplicar")
    assert snapshot(project) == before and term.last_transaction is None


def test_markdown_fence_around_whole_file_is_removed_and_reported(project):
    fenced = "```python\n" + BILLING_OK + "```"
    agent, _ = agent_with(reply(("agenda/billing.py", fenced)))
    proposal = agent.propose(project, "corrija")
    assert proposal.changes[0].content == BILLING_OK
    assert any("cerca" in w for w in proposal.report.warnings)
    assert proposal.report.state == STATE_READY
    # cerca no meio do arquivo não é mexida: a sintaxe reprova
    agent, _ = agent_with(reply(("agenda/billing.py", BILLING_OK + "```\nlixo\n```\n")))
    assert agent.propose(project, "corrija").report.state == STATE_INVALID


# ---------- modo sem regressões (projeto que já tem testes falhando) ----------

M_OLD = "def a():\n    return 1\n\n\ndef b():\n    return 0\n\n\ndef c():\n    return 0\n"
M_TESTS = ("from m import a, b, c\n\n"
           "def test_a():\n    assert a() == 1\n\n"
           "def test_b():\n    assert b() == 2\n\n"
           "def test_c():\n    assert c() == 3\n")


@pytest.fixture
def failing_project(tmp_path):
    root = tmp_path / "ja_falha"
    (root / "tests").mkdir(parents=True)
    (root / "m.py").write_text(M_OLD, encoding="utf-8")
    (root / "tests" / "test_m.py").write_text(M_TESTS, encoding="utf-8")
    (root / "tests" / "conftest.py").write_text("import sys, pathlib\nsys.path.insert(0, str(pathlib.Path(__file__).parent.parent))\n", encoding="utf-8")
    return root


def nr_agent(*answers):
    return agent_with(*answers, test_mode="no_regression")


def test_all_pass_mode_blocks_a_good_partial_fix_but_no_regression_mode_allows_it(failing_project):
    good = "def a():\n    return 1\n\n\ndef b():\n    return 2\n\n\ndef c():\n    return 0\n"   # conserta só b
    agent, _ = agent_with(reply(("m.py", good)))
    assert agent.propose(failing_project, "x").report.state == STATE_TESTS_FAILED
    before = snapshot(failing_project)
    agent, _ = nr_agent(reply(("m.py", good)))
    report = agent.propose(failing_project, "x").report
    assert report.state == STATE_READY and report.can_apply
    assert (report.comparison["baseline_passed"], report.comparison["passed"], report.comparison["total"]) == (1, 2, 3)
    assert report.comparison["gains"] == ["tests.test_m::test_b"] or any("test_b" in g for g in report.comparison["gains"])
    assert report.comparison["regressions"] == []
    text = report.describe()
    assert "1 → 2 de 3 passam" in text and "regressões: nenhuma" in text
    assert snapshot(failing_project) == before


def test_no_regression_mode_blocks_when_a_passing_test_breaks_even_with_a_gain(failing_project):
    swap = "def a():\n    return 0\n\n\ndef b():\n    return 2\n\n\ndef c():\n    return 0\n"   # conserta b, quebra a
    before = snapshot(failing_project)
    agent, _ = nr_agent(reply(("m.py", swap)))
    proposal = agent.propose(failing_project, "x")
    report = proposal.report
    assert report.state == STATE_TESTS_FAILED and not report.can_apply
    assert any("test_a" in r for r in report.comparison["regressions"])
    assert any("test_b" in g for g in report.comparison["gains"])
    with pytest.raises(ProposalBlocked):
        agent.apply(failing_project, proposal)
    assert snapshot(failing_project) == before


def test_no_regression_mode_blocks_when_nothing_improves(failing_project):
    same = M_OLD + "\n# comentário\n"
    agent, _ = nr_agent(reply(("m.py", same)))
    report = agent.propose(failing_project, "x").report
    assert report.state == STATE_TESTS_FAILED
    assert "nenhum teste passou a passar" in report.tests_note
    assert report.comparison["gains"] == []


def test_no_regression_mode_with_baseline_already_green_just_needs_no_regressions(project):
    agent, _ = nr_agent(reply(("agenda/billing.py", BILLING_OK)))
    report = agent.propose(project, "x").report
    assert report.state == STATE_READY
    assert report.comparison["regressions"] == [] and report.comparison["passed"] == report.comparison["total"]


def test_no_regression_mode_unmeasurable_baseline_is_not_verified_never_approved(tmp_path):
    root = tmp_path / "base_quebrada"
    (root / "tests").mkdir(parents=True)
    (root / "m.py").write_text("def f(:\n", encoding="utf-8")        # original nem importa
    (root / "tests" / "test_m.py").write_text("def test_x():\n    assert True\n", encoding="utf-8")
    (root / ".fabrica").mkdir()
    (root / ".fabrica" / "verify.json").write_text(json.dumps(
        {"commands": [["python3", "-c", "import time; time.sleep(30)"]], "timeout_s": 1}), encoding="utf-8")
    agent, _ = nr_agent(reply(("m.py", "def f():\n    return 1\n")))
    report = agent.propose(root, "x").report
    assert report.tests == TESTS_NOT_VERIFIED and "original" in report.tests_note
    assert "aprovados" not in report.describe()


def test_terminal_flag_sem_regressoes_applies_and_rolls_back_by_hash(tmp_path, failing_project, capsys):
    good = "def a():\n    return 1\n\n\ndef b():\n    return 2\n\n\ndef c():\n    return 0\n"
    term = make_terminal(tmp_path, failing_project, FakeAI(reply(("m.py", good))))
    h0 = hashlib.sha256((failing_project / "m.py").read_bytes()).hexdigest()
    term.execute("/propor --sem-regressoes --arquivos m.py conserte b")
    out = capsys.readouterr().out
    assert "modo sem regressões" in out and "1 → 2 de 3 passam" in out and "pronta para aprovação" in out
    term.execute("/aplicar")
    assert (failing_project / "m.py").read_text() == good
    term.execute("/rollback")
    assert hashlib.sha256((failing_project / "m.py").read_bytes()).hexdigest() == h0


# ---------- 5. segunda tentativa com o resultado dos testes ----------

BAD_SYNTAX = reply(("agenda/billing.py", "def cents(v:\n    return 1\n"))
BAD_LOGIC = reply(("agenda/billing.py", "def cents(v):\n    return 0\n"))
GOOD = reply(("agenda/billing.py", BILLING_OK))


def test_feedback_round_fixes_syntax_error_and_is_verified_again(project):
    agent, ai = agent_with(BAD_SYNTAX, GOOD)
    report = agent.propose(project, "corrija").report
    assert len(ai.calls) == 2 and report.can_apply
    assert "SINTAXE" in ai.calls[1]["prompt"] and ai.calls[1]["schema"] == PROPOSAL_SCHEMA
    assert len(report.attempts) == 2 and "proposta inválida" in report.attempts[0]
    assert "tentativa 2" in report.describe()


def test_feedback_has_failing_assertion_but_never_the_test_source(project):
    agent, ai = agent_with(BAD_LOGIC, GOOD)
    report = agent.propose(project, "corrija").report
    prompt = ai.calls[1]["prompt"]
    assert report.can_apply
    assert "assert 0 == 115" in prompt            # linha de falha do pytest
    assert "def test_cents" not in prompt.split("RESULTADO REAL DA VERIFICAÇÃO")[1]
    assert "return 0" in prompt                    # a proposta anterior é reenviada


def test_still_failing_after_feedback_stays_blocked_with_at_most_two_model_calls(project):
    before = snapshot(project)
    agent, ai = agent_with(BAD_LOGIC, BAD_LOGIC)
    proposal = agent.propose(project, "corrija")
    assert len(ai.calls) == 2 and not proposal.report.can_apply
    with pytest.raises(ProposalBlocked):
        agent.apply(project, proposal)
    assert snapshot(project) == before


def test_feedback_can_be_turned_off(project):
    agent, ai = agent_with(BAD_LOGIC, GOOD, feedback_rounds=0)
    report = agent.propose(project, "corrija").report
    assert len(ai.calls) == 1 and not report.can_apply and len(report.attempts) == 1


def test_unparseable_second_answer_keeps_first_report(project):
    agent, ai = agent_with(BAD_LOGIC, "lixo", "lixo")
    report = agent.propose(project, "corrija").report
    assert report.state == STATE_TESTS_FAILED and "resposta inválida" in report.attempts[-1]


def test_ready_first_proposal_makes_no_second_call(project):
    agent, ai = agent_with(GOOD)
    assert agent.propose(project, "corrija").report.can_apply and len(ai.calls) == 1


def test_cli_flag_disables_feedback():
    from app.cli import TerminalApp as T
    import inspect
    assert "sem-feedback" in inspect.getsource(T)


def test_decimal_guidance_only_for_money_requests(project):
    agent, ai = agent_with(GOOD)
    agent.propose(project, "corrija o arredondamento de centavos")
    assert "Decimal" in ai.calls[0]["prompt"] and "ROUND_HALF_UP" in ai.calls[0]["prompt"]
    agent, ai = agent_with(GOOD)
    agent.propose(project, "renomeie uma variável")
    assert "Decimal" not in ai.calls[0]["prompt"]
