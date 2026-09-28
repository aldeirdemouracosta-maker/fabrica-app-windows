
from pathlib import Path
import tempfile

from app.logging.session_log import SessionLogger


def test_session_logger_writes_and_reads_tail():
    with tempfile.TemporaryDirectory() as td:
        logger = SessionLogger(Path(td))
        logger.write("primeira")
        logger.write("segunda")
        text = logger.tail()
        assert "primeira" in text
        assert "segunda" in text
