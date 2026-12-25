"""A gravação não pode traduzir finais de linha (no Windows o modo texto faria \\r\\r\\n)."""
import pytest

from app.agent.proposal import FileChange
from app.agent.transaction import ChangeTransaction


@pytest.mark.parametrize("content", ["a = 1\nb = 2\n", "a = 1\r\nb = 2\r\n"])
def test_apply_writes_exact_line_endings(tmp_path, content):
    (tmp_path / "m.py").write_bytes(b"a = 0\n")
    ChangeTransaction(tmp_path).apply([FileChange(path="m.py", content=content, reason="teste")])
    assert (tmp_path / "m.py").read_bytes() == content.encode()
