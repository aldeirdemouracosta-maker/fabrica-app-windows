
from pathlib import Path
import tempfile

from app.core.session_state import SessionStore, SessionState


def test_session_round_trip():
    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "session.json"
        store = SessionStore(path)
        state = SessionState(
            project_path="C:/demo",
            open_files=["C:/demo/a.py", "C:/demo/b.py"],
            active_file="C:/demo/b.py",
            window_width=1400,
            window_height=900,
        )
        store.save(state)
        got = store.load()
        assert got.project_path == "C:/demo"
        assert got.open_files == ["C:/demo/a.py", "C:/demo/b.py"]
        assert got.active_file == "C:/demo/b.py"
        assert got.window_width == 1400


def test_session_invalid_json_falls_back():
    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "session.json"
        path.write_text("{broken", encoding="utf-8")
        got = SessionStore(path).load()
        assert got.project_path is None
        assert got.open_files == []
