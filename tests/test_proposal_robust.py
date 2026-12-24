import json

import pytest

from app.agent.proposal import ProposalError, parse_proposal, TRUNCATED_HINT
from app.ai.task_policy import TaskPolicyManager

GOOD = {"summary": "ok", "changes": [{"path": "a.py", "content": "x = 1\n"}]}


def test_json_with_text_around_or_thinking_is_accepted():
    text = "<think>vou pensar</think>Claro! Aqui está:\n" + json.dumps(GOOD) + "\nEspero ter ajudado."
    assert parse_proposal(text).changes[0].path == "a.py"


def test_truncated_answer_gets_clear_message():
    cut = json.dumps(GOOD)[:-25]
    with pytest.raises(ProposalError) as e:
        parse_proposal(cut)
    assert str(e.value) == TRUNCATED_HINT


def test_code_tasks_have_room_for_whole_files(tmp_path):
    policies = TaskPolicyManager(tmp_path / "task_policies.json")
    assert policies.get("fix").max_tokens == 4096 and policies.get("fix").context_window == 16384
    assert policies.get("chat").max_tokens == 1024
    saved = policies.get("fix")
    saved.max_tokens = 3000
    policies.set(saved)
    assert policies.get("fix").max_tokens == 3000          # escolha do usuário continua valendo
