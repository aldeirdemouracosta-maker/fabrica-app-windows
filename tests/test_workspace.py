
from pathlib import Path
import tempfile
import zipfile

from app.core.workspace import WorkspaceManager, WorkspaceError


def test_detect_python_stack():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td) / "demo"
        root.mkdir()
        (root / "requirements.txt").write_text("PySide6\n", encoding="utf-8")
        mgr = WorkspaceManager(Path(td) / "workspace")
        info = mgr.inspect_project(root)
        assert info.stack == "Python / PySide6"
        assert "requirements.txt" in info.manifests


def test_checkpoint_created():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td) / "demo"
        root.mkdir()
        (root / "a.py").write_text("print('ok')\n", encoding="utf-8")
        mgr = WorkspaceManager(Path(td) / "workspace")
        out = mgr.create_checkpoint(root, "test")
        assert out.exists()
        assert ".fabrica" in str(out)


def test_zip_slip_rejected():
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        zpath = td / "evil.zip"
        with zipfile.ZipFile(zpath, "w") as zf:
            zf.writestr("../escape.txt", "bad")
        mgr = WorkspaceManager(td / "workspace")
        try:
            mgr.import_zip(zpath)
        except WorkspaceError:
            pass
        else:
            raise AssertionError("Zip Slip deveria ter sido recusado")


def test_valid_zip_import():
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        zpath = td / "ok.zip"
        with zipfile.ZipFile(zpath, "w") as zf:
            zf.writestr("proj/requirements.txt", "requests\n")
            zf.writestr("proj/main.py", "print('ok')\n")
        mgr = WorkspaceManager(td / "workspace")
        info = mgr.import_zip(zpath)
        assert info.root.exists()
        assert info.stack.startswith("Python")
        assert (info.root / ".fabrica" / "checkpoints").exists()
