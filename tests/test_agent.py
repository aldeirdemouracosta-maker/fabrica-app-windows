
from pathlib import Path
import tempfile

from app.agent.proposal import parse_proposal, ProposalError
from app.agent.transaction import ChangeTransaction, TransactionError
from app.agent.context_builder import ContextBuilder


def test_parse_valid_proposal():
    p = parse_proposal('{"summary":"x","changes":[{"path":"a.py","content":"print(2)\\n","reason":"r"}]}')
    assert p.summary == "x"
    assert p.changes[0].path == "a.py"


def test_transaction_apply_and_rollback():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        f = root / "a.py"
        f.write_text("print(1)\n", encoding="utf-8")

        proposal = parse_proposal(
            '{"summary":"change","changes":[{"path":"a.py","content":"print(2)\\n"}]}'
        )
        tx = ChangeTransaction(root)
        diff = tx.preview(proposal.changes)
        assert "-print(1)" in diff
        assert "+print(2)" in diff

        txid = tx.apply(proposal.changes, proposal.summary)
        assert f.read_text(encoding="utf-8") == "print(2)\n"

        tx.rollback(txid)
        assert f.read_text(encoding="utf-8") == "print(1)\n"


def test_transaction_blocks_escape():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td) / "proj"
        root.mkdir()
        tx = ChangeTransaction(root)
        try:
            tx.validate_relative_path("../escape.txt")
        except TransactionError:
            pass
        else:
            raise AssertionError("Path traversal deveria ser bloqueado")


def test_transaction_blocks_fabrica():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        tx = ChangeTransaction(root)
        try:
            tx.validate_relative_path(".fabrica/config.json")
        except TransactionError:
            pass
        else:
            raise AssertionError(".fabrica deveria ser protegida")


def test_context_builder_reads_text_files():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        (root / "main.py").write_text("def hello():\\n    return 'oi'\\n", encoding="utf-8")
        (root / "binary.bin").write_bytes(b"\\x00\\x01\\x02")
        ctx = ContextBuilder().build(root, "hello")
        assert "FILE: main.py" in ctx
        assert "def hello" in ctx
        assert "binary.bin" not in ctx
