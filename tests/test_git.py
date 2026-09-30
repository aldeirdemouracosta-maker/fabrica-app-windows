"""Git local de verdade (repositórios temporários) e API do GitHub simulada."""

import shutil

import pytest

from fabrica.core import gitops

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git não instalado")


def _repo(path):
    path.mkdir()
    gitops.init_repo(path)
    gitops.set_identity(path, "Teste", "teste@example.com")
    return path


def test_init_commit_log_status(tmp_path):
    root = _repo(tmp_path / "p")
    assert gitops.is_repo(root)
    assert ".fabrica/" in (root / ".gitignore").read_text(encoding="utf-8")
    st = gitops.status(root)
    assert st.branch == "main" and ("novo", ".gitignore") in st.files
    (root / "a.txt").write_text("1", encoding="utf-8")
    (root / ".fabrica").mkdir()
    (root / ".fabrica" / "estado.json").write_text("{}", encoding="utf-8")
    h = gitops.commit(root, "Primeiro commit")
    assert h
    assert gitops.commit(root, "nada") is None
    assert gitops.status(root).files == []            # .fabrica ignorada
    [c] = gitops.log(root)
    assert c.subject == "Primeiro commit" and c.author == "Teste"
    assert "a.txt" in gitops.show(root, c.hash)


def test_commit_only_given_paths_and_revert(tmp_path):
    root = _repo(tmp_path / "p")
    (root / "a.txt").write_text("1", encoding="utf-8")
    gitops.commit(root, "base")
    (root / "a.txt").write_text("2", encoding="utf-8")
    (root / "b.txt").write_text("do usuário", encoding="utf-8")
    assert gitops.commit(root, "Fábrica: altera a", ["a.txt"])
    assert [p for _, p in gitops.status(root).files] == ["b.txt"]   # o resto fica para o usuário
    gitops.revert(root, "HEAD")
    assert (root / "a.txt").read_text(encoding="utf-8") == "1"
    assert gitops.log(root)[0].subject.startswith("Revert")


def test_branches(tmp_path):
    root = _repo(tmp_path / "p")
    (root / "a.txt").write_text("1", encoding="utf-8")
    gitops.commit(root, "base")
    gitops.create_branch(root, "feature/login")
    cur, names = gitops.branches(root)
    assert cur == "feature/login" and set(names) == {"main", "feature/login"}
    gitops.switch_branch(root, "main")
    assert gitops.branches(root)[0] == "main"
    with pytest.raises(gitops.GitError):
        gitops.create_branch(root, "nome com espaço")


def test_push_pull_clone_with_local_remote(tmp_path):
    remote = tmp_path / "remoto.git"
    gitops.run_git(tmp_path, "init", "--bare", "-b", "main", str(remote))
    root = _repo(tmp_path / "p")
    with pytest.raises(gitops.GitError, match="Publicar no GitHub"):
        gitops.push(root)
    (root / "a.txt").write_text("1", encoding="utf-8")
    gitops.commit(root, "base")
    gitops.set_remote(root, str(remote))
    gitops.push(root)
    st = gitops.status(root)
    assert st.upstream == "origin/main" and st.ahead == 0 and st.remote == str(remote)

    copy = gitops.clone(str(remote), tmp_path / "copia")
    assert (copy / "a.txt").read_text(encoding="utf-8") == "1"
    gitops.set_identity(copy, "Outro", "o@example.com")
    (copy / "b.txt").write_text("2", encoding="utf-8")
    gitops.commit(copy, "de outro PC")
    gitops.push(copy)
    gitops.pull(root)
    assert (root / "b.txt").exists()
    with pytest.raises(gitops.GitError, match="não está vazia"):
        gitops.clone(str(remote), tmp_path / "copia")


def test_ahead_count_and_messages(tmp_path):
    remote = tmp_path / "r.git"
    gitops.run_git(tmp_path, "init", "--bare", "-b", "main", str(remote))
    root = _repo(tmp_path / "p")
    (root / "a.txt").write_text("1", encoding="utf-8")
    gitops.commit(root, "base")
    gitops.set_remote(root, str(remote))
    gitops.push(root)
    (root / "a.txt").write_text("2", encoding="utf-8")
    gitops.commit(root, "local")
    assert gitops.status(root).ahead == 1
    assert gitops.suggest_message([("alterado", "src/app.py"), ("novo", "b.txt")]) == "Atualiza app.py, b.txt"


def test_token_is_masked_and_sent_as_header():
    args = gitops._auth_args("ghp_segredo123")
    assert "ghp_segredo123" not in " ".join(args) and args[0] == "-c"
    assert gitops._mask("falhou ghp_segredo123", "ghp_segredo123") == "falhou [TOKEN]"


def test_slug_and_names():
    assert gitops.github_slug("https://github.com/ana/app.git") == ("ana", "app")
    assert gitops.github_slug("git@github.com:ana/app.git") == ("ana", "app")
    assert gitops.github_slug("https://gitlab.com/ana/app") is None
    assert gitops.repo_name_from_url("https://github.com/ana/meu-app.git") == "meu-app"


class Resp:
    def __init__(self, status, data):
        self.status_code = status
        self._data = data
        self.content = b"x"

    def json(self):
        return self._data


class Session:
    def __init__(self, routes):
        self.routes = routes
        self.calls = []

    def request(self, method, url, **kw):
        self.calls.append((method, url, kw))
        return self.routes[(method, url.replace(gitops.GITHUB_API, ""))]


def test_github_api():
    s = Session({
        ("GET", "/user"): Resp(200, {"login": "ana", "id": 7, "email": None}),
        ("POST", "/user/repos"): Resp(201, {"clone_url": "https://github.com/ana/x.git", "html_url": "h"}),
        ("POST", "/repos/ana/x/pulls"): Resp(422, {"message": "Validation Failed",
                                                  "errors": [{"message": "A pull request already exists"}]}),
        ("GET", "/repos/ana/x/actions/runs"): Resp(200, {"workflow_runs": [
            {"name": "CI", "status": "completed", "conclusion": "success", "head_branch": "main",
             "html_url": "u", "created_at": "2026-09-30T06:10:20Z", "display_title": "t"}]}),
        ("GET", "/repos/ana/nada"): Resp(404, {"message": "Not Found"}),
    })
    gh = gitops.GitHub("tok", s)
    assert gh.commit_email() == "7+ana@users.noreply.github.com"
    assert gh.create_repo("x")["clone_url"].endswith("x.git")
    assert s.calls[1][2]["json"]["private"] is True
    assert s.calls[0][2]["headers"]["Authorization"] == "Bearer tok"
    with pytest.raises(gitops.GitError, match="already exists"):
        gh.create_pr("ana", "x", "dev", "main", "t")
    [run] = gh.runs("ana", "x")
    assert run.conclusion == "success" and run.created == "2026-09-30 06:10"
    with pytest.raises(gitops.GitError, match="Não encontrado"):
        gh.default_branch("ana", "nada")
    bad = gitops.GitHub("t", Session({("GET", "/user"): Resp(401, {"message": "Bad credentials"})}))
    with pytest.raises(gitops.GitError, match="inválido"):
        bad.user()
