"""Package the validated Windows standalone folder and third-party notices."""
from importlib import metadata
import argparse
from pathlib import Path
import sys
import zipfile

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument("--binary-dir", type=Path, default=root / "dist/terminal/run_cli.dist")
binary_root = parser.parse_args().binary_dir.resolve()
assert (binary_root / "fabrica.exe").is_file()
archive = root.parent / "Fabrica-Terminal-Windows-Nuitka.zip"
packages = ["requests", "urllib3", "certifi", "charset-normalizer", "idna", "keyring",
            "jaraco.classes", "jaraco.context", "jaraco.functools", "more-itertools",
            "psutil", "pywin32-ctypes"]
with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as package:
    for path in binary_root.rglob("*"):
        if path.is_file():
            package.write(path, "Fabrica-Terminal/" + path.relative_to(binary_root).as_posix())
    package.write(root / "docs/GUIA-TERMINAL.md", "Fabrica-Terminal/GUIA-TERMINAL.md")
    package.writestr("Fabrica-Terminal/LEIA-ME.txt",
                    "Extraia toda esta pasta. Abra um terminal e execute fabrica.exe --project CAMINHO.\n"
                    "Mantenha as DLLs junto ao executável. Não é o instalador da interface gráfica.\n"
                    "Modelos e CLIs externos são instalados separadamente. Veja GUIA-TERMINAL.md.\n")
    for name in packages:
        distribution = metadata.distribution(name)
        for entry in distribution.files or []:
            if any(word in entry.name.lower() for word in ("license", "copying", "notice")):
                path = Path(distribution.locate_file(entry))
                if path.is_file():
                    package.write(path, f"Fabrica-Terminal/licenses/{name}/{entry.name}")
    python_license = Path(sys.base_prefix) / "LICENSE.txt"
    if python_license.exists():
        package.write(python_license, "Fabrica-Terminal/licenses/Python-LICENSE.txt")
with zipfile.ZipFile(archive) as package:
    assert package.testzip() is None
    print(f"{archive.name}: {len(package.namelist())} arquivos, {archive.stat().st_size} bytes")
