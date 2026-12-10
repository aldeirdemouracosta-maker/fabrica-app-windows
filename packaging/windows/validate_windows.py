
from pathlib import Path
import json
from app.windows.validator import WindowsValidator

if __name__ == "__main__":
    report = WindowsValidator(Path(__file__).resolve().parents[2]).run()
    print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
    raise SystemExit(1 if report.overall == "FAIL" else 0)
