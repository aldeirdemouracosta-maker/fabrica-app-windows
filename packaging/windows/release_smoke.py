from pathlib import Path
import sys
import json

def main():
    root = Path(__file__).resolve().parents[2]
    pack = root / "packaging" / "windows"
    required = [
        root / "run.py",
        root / "requirements.txt",
        root / "app",
        root / "docs",
        pack / "installer",
        pack / "build_scripts",
    ]
    missing = [str(p) for p in required if not p.exists()]
    if missing:
        print(json.dumps({"status":"FAIL","missing":missing}, indent=2))
        return 1
    print(json.dumps({"status":"PASS","root":str(root)}, indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
