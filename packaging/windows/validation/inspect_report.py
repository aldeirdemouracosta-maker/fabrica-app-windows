
from pathlib import Path
import sys

def main(path_str):
    path = Path(path_str)
    if path.suffix.lower() == ".zip":
        print("Envie este ZIP de relatório ao ChatGPT para análise.")
        return 0
    base = path if path.is_dir() else path.parent
    for name in ("summary.json", "results.json", "validation.log"):
        p = base / name
        if p.exists():
            print(f"\n===== {name} =====")
            print(p.read_text(encoding="utf-8", errors="replace"))
    return 0

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Uso: python packaging/windows/validation/inspect_report.py <pasta-ou-zip>")
        raise SystemExit(2)
    raise SystemExit(main(sys.argv[1]))
