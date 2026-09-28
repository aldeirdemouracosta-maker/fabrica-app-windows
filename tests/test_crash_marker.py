
from pathlib import Path
import tempfile
from app.recovery.crash_marker import CrashMarker

def test_crash_marker_lifecycle():
    with tempfile.TemporaryDirectory() as td:
        m = CrashMarker(Path(td)/"run.json")
        assert m.previous_unclean_exit() is False
        m.mark_start()
        assert m.previous_unclean_exit() is True
        m.mark_clean_exit()
        assert m.previous_unclean_exit() is False
