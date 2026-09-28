import zipfile

import pytest

from fabrica.agent.history import ChangeSet, History
from fabrica.core.checks import Check, parse_problems, plan_checks, run_check, scan_secrets
from fabrica.core.workspace import WorkspaceError, export_zip, import_zip, inspect_project
from fabrica.agent.tools import ToolBox


def make_zip(path, entries):
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return path


def test_import_zip_strips_single_top_folder(tmp_path):
    z = make_zip(tmp_path / "app.zip", {"meu-app/main.py": "print(1)", "meu-app/src/a.py": "x=1"})
    dest = import_zip(z, tmp_path / "projetos")
    assert dest.name == "meu-app"
    assert (dest / "main.py").read_text() == "print(1)" and (dest / "src" / "a.py").exists()
    again = import_zip(z, tmp_path / "projetos")
    assert again.name == "meu-app-2"


def test_import_zip_without_top_folder_uses_zip_name(tmp_path):
    z = make_zip(tmp_path / "site.zip", {"index.html": "<h1>", "css/a.css": ""})
    assert import_zip(z, tmp_path / "p").name == "site"


@pytest.mark.parametrize("bad", ["../fora.txt", "/abs.txt", "a/../../fora.txt", "C:/win.txt"])
def test_import_zip_rejects_zip_slip(tmp_path, bad):
    z = make_zip(tmp_path / "mal.zip", {bad: "x"})
    with pytest.raises(WorkspaceError):
        import_zip(z, tmp_path / "p")
    assert not (tmp_path / "fora.txt").exists()


def test_import_invalid_zip(tmp_path):
    (tmp_path / "x.zip").write_text("não é zip")
    with pytest.raises(WorkspaceError):
        import_zip(tmp_path / "x.zip", tmp_path / "p")


def test_export_zip_skips_heavy_folders(tmp_path):
    proj = tmp_path / "proj"
    (proj / "node_modules").mkdir(parents=True)
    (proj / "node_modules" / "x.js").write_text("")
    (proj / "app.js").write_text("")
    out, count = export_zip(proj, tmp_path / "saida.zip")
    names = zipfile.ZipFile(out).namelist()
    assert names == ["proj/app.js"] and count == 1


def test_inspect_project(tmp_path):
    (tmp_path / "requirements.txt").write_text("PySide6\n")
    (tmp_path / "tests").mkdir()
    (tmp_path / "README.md").write_text("")
    info = inspect_project(tmp_path)
    assert "Python" in info.stack and "PySide6" in info.stack
    assert info.has_tests and info.has_readme and info.manifests == ["requirements.txt"]


def test_plan_checks_node(tmp_path):
    (tmp_path / "package.json").write_text('{"scripts": {"build": "vite build", "test": "vitest"}}')
    names = [c.name for c in plan_checks(tmp_path)]
    assert names == ["Dependências (npm install)", "Build", "Testes (npm)", "Segredos no código"]


def test_secret_scan_and_check(tmp_path):
    (tmp_path / ".env").write_text("API_KEY=abcdefghijklmnop\n")
    assert scan_secrets(tmp_path) == [".env:1: possível segredo exposto"]
    result = run_check(Check("Segredos no código", None), tmp_path, ToolBox(tmp_path))
    assert result.status == "FAIL"


def test_missing_tool_is_skip(tmp_path):
    r = run_check(Check("X", "ferramenta-inexistente-xyz", needs="ferramenta-inexistente-xyz"), tmp_path, ToolBox(tmp_path))
    assert r.status == "SKIP"


def test_parse_problems(tmp_path):
    (tmp_path / "app.py").write_text("x\n")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.ts").write_text("x\n")
    out = (f'  File "{tmp_path / "app.py"}", line 1, in <module>\n    x\nNameError\n'
           "src/a.ts(3,5): error TS2304: Cannot find name 'y'.\n"
           "app.py:1: AssertionError\n"
           "/etc/passwd:1: fora do projeto\n")
    probs = parse_problems(out, tmp_path)
    assert [(p.path, p.line) for p in probs] == [("app.py", 1), ("src/a.ts", 3)]


def test_history_diff(tmp_path):
    (tmp_path / "a.txt").write_text("um\n")
    cs = ChangeSet(tmp_path, "t")
    cs.write("a.txt", "dois\n")
    diff = History(tmp_path).diff(cs.id)
    assert "-um" in diff and "+dois" in diff
