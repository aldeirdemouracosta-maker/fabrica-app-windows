import subprocess

import pytest

from app.agent.rattle_policy import decide
from app.agent.session import ACTIONS


def test_protocol_order():
    assert ACTIONS == ("list_files", "read_file", "search", "edit_file", "write_file",
                       "run_gates", "update_plan", "remember", "finish")


@pytest.mark.parametrize("op,state,code", [
    (0, {"bad": 2}, 20), (0, {"bad": 3}, 21),
    (6, {"repeats": 2}, 22), (6, {"repeats": 3, "warned": True}, 23),
    (9, {"pending": True, "green_mode": True}, 24),
    (9, {"green_mode": True, "changed": True, "passed": True}, 25),
    (9, {"green_mode": True}, 26), (9, {"green_mode": True, "passed": True}, 9),
    (10, {"unread": True}, 30), (10, {"green_mode": True, "protected": True}, 31),
    (10, {"protected": True}, 10), (11, {"cached": True}, 32),
    (11, {"changed": True, "cached": True}, 11),
])
def test_decision(op, state, code):
    assert decide(op, **state) == code


def test_disagreement_stops(monkeypatch, tmp_path):
    monkeypatch.setenv("FABRICA_RATTLE", str(tmp_path / "engine"))
    def wrong(argv, **kw):
        assert not kw["shell"] and kw["timeout"] == 3
        assert len(kw["input"]) == 12
        return subprocess.CompletedProcess(argv, 9)
    monkeypatch.setattr(subprocess, "run", wrong)
    with pytest.raises(RuntimeError, match="divergente"):
        decide(9, green_mode=True)


def test_missing_binary_stops(monkeypatch, tmp_path):
    monkeypatch.setenv("FABRICA_RATTLE", str(tmp_path / "missing"))
    with pytest.raises(RuntimeError, match="interrompida"):
        decide(1)


@pytest.mark.parametrize("op,args,expected", [
    (12, (0,0,0,0,0), 40), (12, (1,1,1,1,1), 40),
    (12, (1,0,0,1,1), 41), (12, (1,0,0,1,0), 42),
    (13, (0,0,0,0), 43), (13, (1,1,1,1), 44),
    (13, (1,0,1,0), 45), (13, (1,0,1,1), 46),
    (14, (1,0,1), 43), (14, (0,1,0), 43), (14, (0,0,0), 44),
    (14, (0,0,1), 46), (15, (1,0,1,0), 47), (15, (1,0,1,1), 48),
    (16, (0,1,1), 49), (16, (1,1,1), 50), (16, (1,0,1), 51),
    (16, (1,0,0), 52), (17, (0,0), 53), (17, (1,2), 54),
    (17, (1,1), 55), (17, (1,0), 56), (18, (1,1,1), 71),
    (18, (0,1,0), 66), (19, (1,0), 57), (19, (0,1), 58),
    (19, (0,0), 59),
])
def test_proposal_and_control(op, args, expected):
    from app.agent.rattle_policy import policy
    assert policy(op, *args) == expected


@pytest.mark.parametrize("offset", [0, 94, 95, 96, 191, 192])
def test_unique_match_window(offset):
    from app.agent.rattle_policy import unique_match
    lines = ["fora"] * offset + [" café ", "a", "b"] + ["fim"] * 97
    assert unique_match(lines, ["café", "a", "b"]) == offset
    assert unique_match(lines + ["café", "a", "b"], ["café", "a", "b"]) is None


def test_unique_match_lengths():
    from app.agent.rattle_policy import unique_match
    for size in (1, 199, 200, 201):
        key = [str(i) for i in range(size)]
        assert unique_match(["x"]*95 + key, key) == 95
    assert unique_match(["a", "a", "a"], ["a", "a"]) is None
    assert unique_match(["a", "a"], ["b"]) is None
