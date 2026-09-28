
from pathlib import Path
import tempfile, json
from app.recovery.config_health import ConfigHealthChecker

def test_detect_recoverable_config():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        p = root/"a.json"
        bak = root/"a.json.bak"
        p.write_text("{bad", encoding="utf-8")
        bak.write_text('{"ok": true}', encoding="utf-8")
        c = ConfigHealthChecker(root)
        items = c.scan()
        assert items[0].status == "RECOVERABLE"
        c.recover_file(p)
        assert json.loads(p.read_text(encoding="utf-8"))["ok"] is True
