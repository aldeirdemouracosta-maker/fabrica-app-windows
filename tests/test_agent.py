
from pathlib import Path
import tempfile

from app.agent.proposal import parse_proposal, ProposalError
from app.agent.transaction import ChangeTransaction, TransactionError
from app.agent.context_builder import ContextBuilder
import pytest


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


@pytest.mark.parametrize("environment", [".venv-cli", ".venv-test", "venv-linux"])
def test_context_prunes_environments_before_accessing_wsl_files(tmp_path, monkeypatch, environment):
    (tmp_path / "main.py").write_text("print('source')", encoding="utf-8")
    dependency = tmp_path / environment / "bin"
    dependency.mkdir(parents=True)
    (dependency / "python").touch()
    (dependency / "dependency.py").write_text("excluded dependency", encoding="utf-8")
    original = Path.is_file
    def guarded(path):
        if environment in path.parts:
            raise AssertionError("O ambiente deve ser ignorado antes de acessar seus arquivos")
        return original(path)
    monkeypatch.setattr(Path, "is_file", guarded)
    context = ContextBuilder().build(tmp_path)
    assert "print('source')" in context
    assert "excluded dependency" not in context


def test_context_skips_winerror_1920_and_keeps_readable_source(tmp_path, monkeypatch):
    (tmp_path / "unreadable.py").touch()
    (tmp_path / "main.py").write_text("print('readable')", encoding="utf-8")
    original = Path.is_file
    def guarded(path):
        if path.name == "unreadable.py":
            raise OSError(1920, "Não é possível o acesso ao arquivo pelo sistema")
        return original(path)
    monkeypatch.setattr(Path, "is_file", guarded)
    assert "print('readable')" in ContextBuilder().build(tmp_path)


def test_context_skips_custom_environment_and_file_links(tmp_path, monkeypatch):
    environment = tmp_path / "custom-python"
    environment.mkdir()
    (environment / "pyvenv.cfg").touch()
    (environment / "dependency.py").write_text("excluded dependency", encoding="utf-8")
    (tmp_path / "linked.py").write_text("excluded link", encoding="utf-8")
    (tmp_path / "main.py").write_text("print('source')", encoding="utf-8")
    original = Path.is_symlink
    monkeypatch.setattr(Path, "is_symlink", lambda path: path.name == "linked.py" or original(path))
    context = ContextBuilder().build(tmp_path)
    assert "print('source')" in context
    assert "excluded" not in context
