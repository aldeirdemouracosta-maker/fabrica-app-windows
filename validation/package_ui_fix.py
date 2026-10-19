"""Package tracked source plus the UI fixes, excluding local settings and dependencies."""
from pathlib import Path
import subprocess
import zipfile

root = Path(__file__).resolve().parents[1]
output = root.parent
extra = [
    ".gitignore", "INICIAR_FABRICA.bat", "tests/test_ui_actions.py",
    "validation/capture_ui.py", "validation/package_ui_fix.py",
    "docs/VALIDACAO-FUNCIONAL-2026-10-18.md",
    "app/ui/desktop_actions.py", "app/ui/desktop_components.py",
    "app/ui/desktop_shell.py", "app/ui/desktop_theme.py",
    "validation/audit_workspace.py", "validation/compare_ui.py", "validation/fetch_fluent_icons.py",
    "docs/AUDITORIA-CONTROLES.md", "docs/GUIA-DESKTOP.md", "design-qa.md",
    "run_cli.py", "requirements-cli.txt", "requirements-build.txt", "INICIAR_TERMINAL.bat",
    "app/cli.py", "app/core/paths.py", "app/ai/endpoints.py", "app/ai/external_cli.py",
    "linux/fabrica.sh", "build_scripts/build_nuitka.py", "tests/test_terminal.py",
    "docs/GUIA-TERMINAL.md", "docs/IMPLEMENTACAO-HIBRIDA.md",
    "validation/smoke_local_ai.py", "validation/smoke_native.py", "validation/validate_linux.sh", ".github/workflows/terminal.yml",
    "validation/package_terminal_binary.py",
    "app/core/project_files.py",
]
for folder in ("app/ui/assets", "docs/audit-desktop"):
    extra.extend(p.relative_to(root).as_posix() for p in (root / folder).rglob("*") if p.is_file())
extra = sorted(set(extra))
tracked = subprocess.check_output(["git", "ls-files", "-z"], cwd=root).decode().split("\0")
files = sorted(set(filter(None, tracked + extra)))
archive = output / "Fabrica-App-Windows-Linux-fonte.zip"
with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as package:
    for name in files:
        package.write(root / name, "fabrica-app-windows/" + name)
patch = subprocess.check_output(["git", "diff", "--binary", "--no-ext-diff", "HEAD"], cwd=root)
for name in extra:
    result = subprocess.run(["git", "diff", "--no-index", "--binary", "--", "NUL", name],
                            cwd=root, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if result.returncode not in (0, 1):
        raise RuntimeError(result.stderr.decode(errors="replace"))
    patch += result.stdout
(output / "Fabrica-App-Windows-Linux.patch").write_bytes(patch)
with zipfile.ZipFile(archive) as package:
    assert package.testzip() is None
    assert not any("/.venv/" in name or "/logs/" in name for name in package.namelist())
    assert "fabrica-app-windows/app/ui/assets/hero-workshop.png" in package.namelist()
    assert "fabrica-app-windows/app/ui/assets/fluent/LICENSE" in package.namelist()
    print(f"{archive.name}: {len(package.namelist())} files, {archive.stat().st_size} bytes")
