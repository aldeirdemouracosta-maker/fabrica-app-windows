
from pathlib import Path
import tempfile, json
from app.core.atomic_json import AtomicJSONStore

def test_atomic_json_save_load():
    with tempfile.TemporaryDirectory() as td:
        p = Path(td)/"x.json"
        s = AtomicJSONStore(p)
        s.save({"a":1})
        assert s.load({})["a"] == 1

def test_atomic_json_recovers_backup():
    with tempfile.TemporaryDirectory() as td:
        p = Path(td)/"x.json"
        s = AtomicJSONStore(p)
        s.save({"a":1})
        s.save({"a":2})
        p.write_text("{broken", encoding="utf-8")
        got = s.load({})
        assert got["a"] == 1
