
from pathlib import Path
import tempfile
from types import SimpleNamespace
import json

from app.reports.hardware_ai_report import HardwareAIReportExporter


class Report:
    def to_dict(self):
        return {"os_name": "Windows", "ram_gb": 16}


class Bench:
    def to_dict(self):
        return {"model": "x", "tokens_per_second": 12.3}


def test_export_report_json():
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "report.json"
        route = SimpleNamespace(task="chat", profile_id="p", model="m")
        regression = SimpleNamespace(
            model="m", status="OK", delta_percent=1.0,
            baseline_tps=10.0, latest_tps=10.1, message="ok"
        )
        HardwareAIReportExporter().export_json(
            p, Report(), [Bench()], [route], [regression]
        )
        data = json.loads(p.read_text(encoding="utf-8"))
        assert data["system"]["ram_gb"] == 16
        assert data["benchmarks"][0]["model"] == "x"
        assert data["routes"][0]["task"] == "chat"
