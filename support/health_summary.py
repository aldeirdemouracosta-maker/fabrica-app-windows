
from pathlib import Path
import json

ROOT = Path(__file__).resolve().parents[1]

def main():
    out = {
        "release": None,
        "latest_validation": None,
    }

    release = ROOT / "release" / "release.json"
    if release.exists():
        try:
            out["release"] = json.loads(release.read_text(encoding="utf-8"))
        except Exception:
            pass

    reports = sorted((ROOT / "validation" / "reports").glob("*/summary.json"))
    if reports:
        try:
            out["latest_validation"] = json.loads(reports[-1].read_text(encoding="utf-8"))
        except Exception:
            pass

    print(json.dumps(out, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
