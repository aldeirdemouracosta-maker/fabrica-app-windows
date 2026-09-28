import sys

import pytest

from fabrica.agent.history import ChangeSet, History, HistoryError, resolve_inside
from fabrica.agent.tools import Cancelled, ToolBox, ToolError, powershell_command, validate


def test_resolve_inside_blocks_escape(tmp_path):
    with pytest.raises(HistoryError):
        resolve_inside(tmp_path, "../fora.txt")
    with pytest.raises(HistoryError):
        resolve_inside(tmp_path, ".fabrica/x.txt")
    assert resolve_inside(tmp_path, "src\\a.py") == (tmp_path / "src" / "a.py").resolve()


def test_write_edit_and_rollback(tmp_path):
    (tmp_path / "a.txt").write_text("olá mundo", encoding="utf-8")
    tools = ToolBox(tmp_path)
    changes = ChangeSet(tmp_path, "teste")
    tools.execute(changes, "edit_file", {"path": "a.txt", "old_text": "mundo", "new_text": "Windows"})
    tools.execute(changes, "write_file", {"path": "novo/b.txt", "content": "novo"})
    tools.execute(changes, "edit_file", {"path": "a.txt", "old_text": "olá", "new_text": "oi"})
    assert (tmp_path / "a.txt").read_text(encoding="utf-8") == "oi Windows"
    assert changes.changed_files == ["a.txt", "novo/b.txt"]

    history = History(tmp_path)
    [entry] = history.entries()
    assert entry.id == changes.id and not entry.rolled_back
    history.rollback(changes.id)
    assert (tmp_path / "a.txt").read_text(encoding="utf-8") == "olá mundo"
    assert not (tmp_path / "novo" / "b.txt").exists()
    assert history.entries()[0].rolled_back
    with pytest.raises(HistoryError):
        history.rollback(changes.id)


def test_edit_requires_unique_match(tmp_path):
    (tmp_path / "b.txt").write_text("x x", encoding="utf-8")
    tools, changes = ToolBox(tmp_path), ChangeSet(tmp_path, "t")
    with pytest.raises(ToolError):
        tools.edit_file(changes, "b.txt", "x", "y")
    with pytest.raises(ToolError):
        tools.edit_file(changes, "b.txt", "z", "y")


def test_edit_tolerates_windows_line_endings(tmp_path):
    (tmp_path / "c.txt").write_bytes(b"linha1\r\nlinha2\r\n")
    tools, changes = ToolBox(tmp_path), ChangeSet(tmp_path, "t")
    tools.edit_file(changes, "c.txt", "linha1\nlinha2", "um\ndois")
    assert (tmp_path / "c.txt").read_bytes() == b"um\r\ndois\r\n"


def test_list_read_search(tmp_path):
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text("def soma(a, b):\n    return a + b\n", encoding="utf-8")
    tools = ToolBox(tmp_path)
    listing = tools.list_dir(".", recursive=True)
    assert "src/app.py" in listing and "node_modules" not in listing
    assert "    2      return a + b" in tools.read_file("src/app.py")
    assert tools.search(r"def \w+") == "src/app.py:1: def soma(a, b):"
    with pytest.raises(ToolError):
        tools.read_file("nao_existe.py")


def test_run_command_output_and_exit_code(tmp_path):
    tools = ToolBox(tmp_path)
    out = tools.run_command(f'"{sys.executable}" -c "print(123); raise SystemExit(3)"')
    assert "123" in out and "[código de saída: 3]" in out


def test_run_command_timeout(tmp_path):
    tools = ToolBox(tmp_path)
    out = tools.run_command(f'"{sys.executable}" -c "import time; time.sleep(30)"', timeout_s=1)
    assert "tempo limite" in out


def test_cancel_before_command(tmp_path):
    tools = ToolBox(tmp_path)
    tools.cancel()
    with pytest.raises(Cancelled):
        tools.run_command("echo oi")


def test_validate():
    assert validate("read_file", {"path": "a"}) is None
    assert validate("read_file", {}) is not None
    assert validate("read_file", None) is not None
    assert validate("inexistente", {}) is not None


def test_powershell_command_handles_quoted_executable():
    cmd = powershell_command('"C:\\Python\\python.exe" -m pytest')
    assert '\n& "C:\\Python\\python.exe" -m pytest\n' in cmd
    assert "UTF8" in cmd and "exit $LASTEXITCODE" in cmd
    assert "\nnpm test\n" in powershell_command("npm test")


def test_run_command_accents(tmp_path):
    tools = ToolBox(tmp_path)
    out = tools.run_command(f'"{sys.executable}" -c "print(\'ação\')"')
    assert "ação" in out
