
from __future__ import annotations

from pathlib import Path
import json
import time


class HardwareAIReportExporter:
    def export_json(self, output_path: Path, system_report, benchmark_results, routes, regressions):
        payload = {
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "system": system_report.to_dict(),
            "benchmarks": [x.to_dict() for x in benchmark_results],
            "routes": [
                {
                    "task": r.task,
                    "profile_id": r.profile_id,
                    "model": r.model,
                }
                for r in routes
            ],
            "regressions": [
                {
                    "model": x.model,
                    "status": x.status,
                    "delta_percent": x.delta_percent,
                    "baseline_tps": x.baseline_tps,
                    "latest_tps": x.latest_tps,
                    "message": x.message,
                }
                for x in regressions
            ],
        }
        output_path = Path(output_path)
        output_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return output_path
