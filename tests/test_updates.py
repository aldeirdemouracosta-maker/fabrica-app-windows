"""Busca de melhorias: testes sem internet (registros e OSV simulados, git local)."""
import json
import subprocess

import pytest

from app.update.dependencies import (
    Dependency, parse_manifests, check_dependencies, query_vulnerabilities,
)
from app.update.self_update import SelfUpdater
from app.update.versions import is_newer, version_key
from app.update.watched_repos import (
    WatchedRepoStore, check_repo, latest_tag_from_ls_remote, _release_api,
)


def test_version_ordering():
    assert is_newer("2.32.3", "2.31.0")
    assert is_newer("1.10.0", "1.9.9")
    assert not is_newer("2.0.0rc1", "2.0.0")
    assert is_newer("b6700", "b6650")
    assert version_key("v1.2") == version_key("1.2.0")


def test_parse_manifests(tmp_path):
    (tmp_path / "requirements.txt").write_text(
        "requests==2.31.0  # http\nPySide6>=6.8,<7\n-r outro.txt\nkeyring[extra]==25.0.0; python_version>'3'\n")
    (tmp_path / "package.json").write_text(json.dumps(
        {"dependencies": {"left-pad": "1.3.0", "react": "^18.2.0"}}))
    (tmp_path / "go.mod").write_text("module x\n\nrequire (\n\tgithub.com/pkg/errors v0.9.1\n)\n")
    deps = {d.name: d for d in parse_manifests(tmp_path)}
    assert deps["requests"].current == "2.31.0"
    assert deps["PySide6"].current is None and deps["PySide6"].spec == ">=6.8,<7"
    assert deps["keyring"].current == "25.0.0"
    assert deps["left-pad"].current == "1.3.0" and deps["react"].current is None
    assert deps["github.com/pkg/errors"].ecosystem == "Go"


class FakeResp:
    def __init__(self, data, status=200):
        self._data, self.status_code, self.ok = data, status, status == 200

    def raise_for_status(self):
        if not self.ok:
            import requests
            raise requests.HTTPError(str(self.status_code))

    def json(self):
        return self._data


class FakeSession:
    def __init__(self):
        self.posts = []

    def get(self, url, **kw):
        if "pypi.org/pypi/requests" in url:
            return FakeResp({"info": {"version": "2.32.3"}, "releases": {}})
        if "registry.npmjs.org/left-pad" in url:
            return FakeResp({"version": "1.3.0"})
        if "api.osv.dev/v1/vulns/GHSA-1" in url:
            return FakeResp({"summary": "Vazamento de cabeçalho", "affected": [
                {"package": {"name": "requests"}, "ranges": [{"events": [{"introduced": "0"}, {"fixed": "2.32.0"}]}]}]})
        return FakeResp({}, 404)

    def post(self, url, json=None, **kw):
        self.posts.append(json)
        results = [{"vulns": [{"id": "GHSA-1"}]} if q["package"]["name"] == "requests" else {}
                   for q in json["queries"]]
        return FakeResp({"results": results})


def test_check_dependencies_finds_outdated_and_vulnerable(tmp_path):
    (tmp_path / "requirements.txt").write_text("requests==2.31.0\n")
    (tmp_path / "package.json").write_text(json.dumps({"dependencies": {"left-pad": "1.3.0"}}))
    session = FakeSession()
    deps = {d.name: d for d in check_dependencies(tmp_path, session)}
    req = deps["requests"]
    assert req.outdated and req.latest == "2.32.3"
    assert req.vulns[0].id == "GHSA-1" and req.vulns[0].fixed == ["2.32.0"]
    assert not deps["left-pad"].outdated and not deps["left-pad"].vulns
    # Só nome/versão vão para o OSV.
    assert session.posts[0]["queries"][0] == {"package": {"name": "requests", "ecosystem": "PyPI"},
                                              "version": "2.31.0"}


def test_unknown_versions_are_not_sent_to_osv():
    session = FakeSession()
    query_vulnerabilities([Dependency("x", "PyPI", ">=1", "requirements.txt")], session)
    assert session.posts == []


def git(cwd, *args):
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True,
                   env={"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
                        "GIT_COMMITTER_EMAIL": "t@t", "PATH": "/usr/bin:/bin", "HOME": str(cwd)})


@pytest.fixture
def upstream_and_clone(tmp_path):
    up = tmp_path / "up"
    up.mkdir()
    git(up, "init", "-q", "-b", "main")
    (up / "run.py").write_text("v1\n")
    git(up, "add", ".")
    git(up, "commit", "-q", "-m", "inicial")
    git(up, "tag", "v1.0.0")
    clone = tmp_path / "clone"
    subprocess.run(["git", "clone", "-q", str(up), str(clone)], check=True, capture_output=True)
    return up, clone


def test_self_update_detects_and_applies(upstream_and_clone):
    up, clone = upstream_and_clone
    assert SelfUpdater(clone).check().available == 0
    (up / "run.py").write_text("v2\n")
    (up / "requirements.txt").write_text("requests\n")
    git(up, "add", ".")
    git(up, "commit", "-q", "-m", "melhoria importante")
    st = SelfUpdater(clone).check()
    assert st.ok and st.available == 1 and "melhoria importante" in st.commits[0]
    assert st.requirements_changed
    ok, msg = SelfUpdater(clone).apply()
    assert ok and "Reinicie" in msg and "install.sh" in msg
    assert (clone / "run.py").read_text() == "v2\n"


def test_self_update_refuses_with_local_changes(upstream_and_clone):
    up, clone = upstream_and_clone
    (up / "run.py").write_text("v2\n")
    git(up, "commit", "-qam", "nova")
    (clone / "run.py").write_text("editado localmente\n")
    ok, msg = SelfUpdater(clone).apply()
    assert not ok and "alterações locais" in msg
    assert (clone / "run.py").read_text() == "editado localmente\n"


def test_self_update_without_git_clone(tmp_path):
    st = SelfUpdater(tmp_path).check()
    assert not st.ok and "clone git" in st.error


def test_watched_repo_detects_new_tag(upstream_and_clone, tmp_path):
    up, _ = upstream_and_clone
    store = WatchedRepoStore(tmp_path / "watched.json")
    assert [r.name for r in store.list()] == ["llama.cpp"]  # lista inicial
    repo = store.add(str(up) if str(up).startswith("http") else "https://exemplo.invalid/x")
    store.remove(repo.url)
    # URL local (file://) para o teste:
    store._save(store.list() + [type(repo)("local", f"file://{up}")])
    local = [r for r in store.list() if r.name == "local"][0]
    st = check_repo(local)
    assert st.latest_tag == "v1.0.0" and st.new_tag and st.new_commits
    store.mark_seen(local.url, st.latest_tag, st.head)
    git(up, "tag", "v1.1.0")
    st2 = check_repo([r for r in store.list() if r.name == "local"][0])
    assert st2.latest_tag == "v1.1.0" and st2.new_tag and not st2.new_commits


def test_latest_tag_and_release_api_hosts():
    out = "a\trefs/tags/b6650\nb\trefs/tags/b6700\nc\trefs/tags/b999\n"
    assert latest_tag_from_ls_remote(out) == "b6700"
    assert _release_api("https://github.com/ggml-org/llama.cpp")[0] == \
        "https://api.github.com/repos/ggml-org/llama.cpp/releases/latest"
    assert "gitlab.com/api/v4/projects/grupo%2Fprojeto" in _release_api("https://gitlab.com/grupo/projeto.git")[0]
    assert _release_api("https://codeberg.org/dono/repo")[0].startswith("https://codeberg.org/api/v1/repos/dono/repo")
    assert _release_api("https://meu-servidor.local/x.git")[0] is None


def test_add_repo_validation(tmp_path):
    store = WatchedRepoStore(tmp_path / "w.json")
    with pytest.raises(ValueError):
        store.add("não é url")
    with pytest.raises(ValueError):
        store.add("https://github.com/ggml-org/llama.cpp")  # já está na lista


def test_report_count_schedule_and_privacy(tmp_path):
    from datetime import datetime, timedelta
    from types import SimpleNamespace
    from app.update.service import UpdateReport, UpdateSchedule, automatic_checks_allowed
    from app.update.self_update import SelfUpdateStatus
    from app.update.dependencies import Vulnerability
    from app.update.watched_repos import RepoStatus, WatchedRepo

    vuln = Dependency("a", "PyPI", "==1", "r.txt", current="1", latest="1", vulns=[Vulnerability("X")])
    old = Dependency("b", "PyPI", "==1", "r.txt", current="1", latest="2")
    fine = Dependency("c", "PyPI", "==2", "r.txt", current="2", latest="2")
    repo = RepoStatus(WatchedRepo("r", "u", seen_tag="v1"), latest_tag="v2")
    report = UpdateReport(app=SelfUpdateStatus(True, available=3), deps=[vuln, old, fine], repos=[repo])
    assert report.count() == 4

    sched = UpdateSchedule(tmp_path / "s.json")
    assert sched.due()
    sched.mark_checked()
    assert not sched.due()
    assert sched.due(datetime.now() + timedelta(hours=25))

    assert automatic_checks_allowed(SimpleNamespace(mode="hybrid"))
    assert not automatic_checks_allowed(SimpleNamespace(mode="offline"))
