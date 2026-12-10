import subprocess

from app.core.git_commit import commit_files, is_git_repo

ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
       "GIT_COMMITTER_EMAIL": "t@t", "PATH": "/usr/bin:/bin"}


def test_commit_only_ai_files(tmp_path, monkeypatch):
    for k, v in ENV.items():
        monkeypatch.setenv(k, v)
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / "a.py").write_text("x = 1\n")
    (tmp_path / "meu.txt").write_text("rascunho do usuário\n")
    assert is_git_repo(tmp_path)
    ok, msg = commit_files(tmp_path, ["a.py"], "Agente: corrige soma")
    assert ok and "corrige soma" in msg
    status = subprocess.run(["git", "-C", str(tmp_path), "status", "--porcelain"],
                            capture_output=True, text=True).stdout
    assert "meu.txt" in status and "a.py" not in status  # arquivo do usuário não entra


def test_not_a_repo(tmp_path):
    assert not is_git_repo(tmp_path)
