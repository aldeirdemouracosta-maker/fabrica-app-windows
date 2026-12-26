import json

import pytest

from app.agent.overlay import Overlay
from app.agent.proposal import ChangeProposal
from app.agent.service import EngineeringAgent, ProposalBlocked
from app.agent.session import AgentSession
from app.agent.transaction import TransactionError


def session(root):
    (root / "a.py").write_bytes(b"x = 1\n")
    steps = iter([dict(action="read_file", path="a.py"),
                  dict(action="edit_file", path="a.py", old="x = 1", new="x = 2"),
                  dict(action="write_file", path="b.py", content="y = 3\n"),
                  dict(action="finish", summary="Exemplo")])
    res = AgentSession(lambda _: json.dumps(next(steps)), Overlay(root)).run("Exemplo")
    assert len(res.changes) == 2 and "+x = 2" in res.diff
    assert res.review is not None
    return EngineeringAgent(None), ChangeProposal(res.summary, res.changes, review=res.review)


@pytest.mark.parametrize("case", ["external", "new", "removed", "tamper", "missing", "divergent"])
def test_review_conflict(tmp_path, monkeypatch, case):
    agent, proposal = session(tmp_path)
    a, b = tmp_path / "a.py", tmp_path / "b.py"
    if case == "external":
        a.write_bytes(b"x = 1\r\n")
    elif case == "new":
        b.write_bytes(b"external")
    elif case == "removed":
        a.unlink()
    elif case == "tamper":
        proposal.changes[0].content = "x = 4"
    elif case == "missing":
        monkeypatch.setenv("FABRICA_RATTLE", str(tmp_path / "missing"))
    else:
        monkeypatch.setenv("FABRICA_RATTLE", str(tmp_path / "fake"))
        from types import SimpleNamespace
        monkeypatch.setattr("app.agent.rattle_policy.subprocess.run", lambda *a, **k: SimpleNamespace(returncode=255))
    def state():
        return {p.name: p.read_bytes() for p in (a, b) if p.exists()}
    before = state()
    with pytest.raises(RuntimeError if case in ("missing", "divergent") else ProposalBlocked):
        agent.apply(tmp_path, proposal)
    assert before == state()


def test_rollback_preflight(tmp_path):
    agent, proposal = session(tmp_path)
    tx = agent.apply(tmp_path, proposal)
    a, b = tmp_path / "a.py", tmp_path / "b.py"
    applied = b.read_bytes()
    b.write_bytes(b"manual")
    with pytest.raises(TransactionError):
        agent.rollback(tmp_path, tx)
    assert a.read_bytes() == b"x = 2\n" and b.read_bytes() == b"manual"
    b.write_bytes(applied)
    agent.rollback(tmp_path, tx)
    assert a.read_bytes() == b"x = 1\n" and not b.exists()


def test_diff_frozen(tmp_path):
    f = tmp_path / "a"
    f.write_bytes(b"antes")
    ov = Overlay(tmp_path)
    ov.edit("a", "antes", "depois")
    f.write_bytes(b"externo")
    assert "-antes\n" in ov.diff() and "+depois" in ov.diff()
    ov.write("vazio", "")
    assert "b/vazio" in ov.diff()
