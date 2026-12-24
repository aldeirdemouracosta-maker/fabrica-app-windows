"""Build on the target OS: python build_scripts/build_nuitka.py --dry-run."""
import argparse
import importlib.util
from pathlib import Path
import shlex
import subprocess
import sys


def command(root, output_dir=None):
    return [sys.executable, "-m", "nuitka", "--mode=standalone",
            "--output-dir=" + str(output_dir or root / "dist/terminal"),
            "--output-filename=fabrica", "--assume-yes-for-downloads",
            "--include-package=keyring.backends", str(root / "run_cli.py")]


def main():
    p = argparse.ArgumentParser(description="Compilar o terminal com Nuitka no SO de destino")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--output-dir", type=Path, help="Permite reconstruir enquanto a versão anterior está aberta")
    args = p.parse_args()
    root = Path(__file__).resolve().parents[1]
    cmd = command(root, args.output_dir)
    if args.dry_run:
        print(shlex.join(cmd))
        return 0
    if importlib.util.find_spec("nuitka") is None:
        p.error("Nuitka não instalado. Use um ambiente dedicado com requirements-cli.txt e requirements-build.txt.")
    return subprocess.call(cmd, cwd=root)


if __name__ == "__main__":
    raise SystemExit(main())
