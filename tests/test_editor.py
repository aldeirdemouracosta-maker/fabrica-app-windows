
from pathlib import Path
import tempfile

from app.editor.document import (
    load_document, save_document, is_text_editable, EditorError
)
from app.editor.search import find_all


def test_load_and_save_document():
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "a.py"
        p.write_text("x = 1\n", encoding="utf-8")

        state = load_document(p)
        assert state.current_text == "x = 1\n"
        assert state.dirty is False

        state.current_text = "x = 2\n"
        assert state.dirty is True

        save_document(state, "x = 2\n")
        assert p.read_text(encoding="utf-8") == "x = 2\n"
        assert state.dirty is False


def test_binary_rejected():
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "x.py"
        p.write_bytes(b"\x00\x01\x02")
        try:
            load_document(p)
        except EditorError:
            pass
        else:
            raise AssertionError("Binário deveria ser recusado")


def test_text_extension_detection():
    assert is_text_editable(Path("main.py"))
    assert is_text_editable(Path("README.md"))
    assert not is_text_editable(Path("image.png"))


def test_search_find_all():
    r = find_all("abc ABC abc", "abc")
    assert len(r) == 3
    assert r[0].start == 0
    assert r[1].start == 4
    assert r[2].start == 8


def test_search_case_sensitive():
    r = find_all("abc ABC abc", "ABC", case_sensitive=True)
    assert len(r) == 1
    assert r[0].start == 4
