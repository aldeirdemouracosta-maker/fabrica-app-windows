"""Pendências, segurança, dependências, forjas, estado salvo e ZIP do app construído."""

import json
import zipfile

from fabrica.core import deps, forges, pending, security
from fabrica.core.state import ProjectState, QueueTask, load_state, resume_prompt, save_state, state_path
from fabrica.core.workspace import build_output, zip_folder
from fabrica.providers.local_provider import LocalProvider


class Resp:
    def __init__(self, data, status=200):
        self.data = data
        self.status_code = status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        return self.data


class Http:
    def __init__(self, routes):
        self.routes = routes
        self.calls = []

    def _find(self, url):
        self.calls.append(url)
        for key, value in self.routes.items():
            if key in url:
                return value if isinstance(value, Resp) else Resp(value)
        return Resp({}, 404)

    def get(self, url, **kw):
        return self._find(url)

    def post(self, url, json=None, **kw):
        self.posted = json
        return self._find(url)


# ------------------------------------------------------------------ pendências

def test_pending_finds_missing_reference_and_todo(tmp_path):
    (tmp_path / "index.html").write_text(
        '<script src="support.js"></script>\n<link href="style.css">\n<a href="https://x.com">x</a>\n'
        '<img src="data:image/png;base64,AA">\n', encoding="utf-8")
    (tmp_path / "style.css").write_text("body{background:url('img/fundo.png')}", encoding="utf-8")
    (tmp_path / "app.js").write_text("import util from './util'\n// TODO: validar formulário\n", encoding="utf-8")
    (tmp_path / "util.js").write_text("export default 1\n", encoding="utf-8")
    items = pending.scan_files(tmp_path)
    titles = [(p.kind, p.path, p.line) for p in items]
    assert ("Arquivo ausente", "index.html", 1) in titles
    assert ("Arquivo ausente", "style.css", 1) in titles          # img/fundo.png
    assert not any("style.css'" in p.title for p in items)         # style.css existe
    assert not any("util" in p.title for p in items)               # ./util resolve para util.js
    todo = [p for p in items if p.kind == "TODO"]
    assert todo and "validar formulário" in todo[0].title and "app.js" in todo[0].fix_prompt


# ------------------------------------------------------------------ segurança

def test_security_scan_orders_by_severity(tmp_path):
    (tmp_path / "app.py").write_text(
        "import os\nos.system('ls ' + nome)\nresult = eval(entrada)\napp.run(debug=True)\n", encoding="utf-8")
    (tmp_path / "page.html").write_text('<a target="_blank" href="x">x</a>\n', encoding="utf-8")
    (tmp_path / ".env").write_text("OPENAI_API_KEY=sk-proj-abcdefghijklmnopqrstuvwxyz0123456789\n", encoding="utf-8")
    found = security.full_scan(tmp_path)
    sev = [f.severity for f in found]
    assert sev == sorted(sev, key={"ALTA": 0, "MÉDIA": 1, "BAIXA": 2}.get)
    cats = {(f.category, f.path) for f in found}
    assert ("Execução dinâmica", "app.py") in cats
    assert ("Injeção de comando", "app.py") in cats
    assert ("Modo debug", "app.py") in cats
    assert ("Link externo", "page.html") in cats
    assert ("Segredo exposto", ".env") in cats


def test_security_ignores_safe_code(tmp_path):
    (tmp_path / "ok.py").write_text("import yaml\nyaml.load(f, Loader=yaml.SafeLoader)\nx = evaluate(1)\n",
                                    encoding="utf-8")
    assert security.scan_code(tmp_path) == []


# ------------------------------------------------------------------ dependências

def test_dependencies_versions_and_vulnerabilities(tmp_path):
    (tmp_path / "requirements.txt").write_text("requests==2.20.0\nflask>=3.0  # web\n-e .\n", encoding="utf-8")
    (tmp_path / "package.json").write_text(json.dumps(
        {"dependencies": {"lodash": "^4.17.4", "local": "file:../x"}, "devDependencies": {"jest": "~29.0.0"}}))
    http = Http({
        "pypi.org/pypi/requests": {"info": {"version": "2.32.3", "license": "Apache-2.0"}},
        "pypi.org/pypi/flask": {"info": {"version": "3.0.0", "license_expression": "BSD-3-Clause"}},
        "registry.npmjs.org/lodash": {"version": "4.17.21", "license": "MIT"},
        "registry.npmjs.org/jest": Resp({}, 500),
        "api.osv.dev": {"results": [{"vulns": [{"id": "GHSA-j8r2-6x86-q33q"}]}, {}, {"vulns": [{"id": "CVE-1"}]}, {}]},
    })
    found, err = deps.analyze(tmp_path, session=http)
    assert err is None
    by = {d.name: d for d in found}
    assert set(by) == {"requests", "flask", "lodash", "jest"}
    assert by["requests"].outdated and by["requests"].vulns[0]["id"] == "GHSA-j8r2-6x86-q33q"
    assert not by["flask"].outdated and by["flask"].license == "BSD-3-Clause"
    assert by["lodash"].outdated and by["lodash"].vulns[0]["link"].endswith("CVE-1")
    assert by["jest"].error and by["jest"].latest is None
    assert http.posted["queries"][0] == {"package": {"name": "requests", "ecosystem": "PyPI"}, "version": "2.20.0"}


def test_dependencies_offline_is_reported(tmp_path):
    (tmp_path / "requirements.txt").write_text("requests==2.20.0\n", encoding="utf-8")
    found, err = deps.analyze(tmp_path, session=Http({}))
    assert found[0].error and err and "OSV" in err


# ------------------------------------------------------------------ forjas

def test_forges_cover_every_profile():
    profiles = {f.profile for f in forges.FORGES}
    assert profiles == set(forges.PROFILES)
    names = {f.name for f in forges.FORGES}
    for n in ("GitHub", "GitLab", "Bitbucket", "Azure Repos", "Gitee", "GitVerse", "Dooray!", "Codeberg",
              "Sourcehut", "OneDev"):
        assert n in names


def test_forge_search_parsers():
    http = Http({
        "api.github.com": {"items": [{"full_name": "a/b", "html_url": "https://github.com/a/b", "description": "d",
                                      "stargazers_count": 10, "license": {"spdx_id": "MIT"},
                                      "pushed_at": "2026-01-02T00:00:00Z"}]},
        "gitlab.com": [{"name_with_namespace": "g / p", "web_url": "https://gitlab.com/g/p", "star_count": 3,
                        "last_activity_at": "2026-02-03T00:00:00Z"}],
        "codeberg.org": {"ok": True, "data": [{"full_name": "c/d", "html_url": "https://codeberg.org/c/d",
                                               "stars_count": 5, "updated_at": "2026-03-04T00:00:00Z"}]},
        "gitee.com": [{"full_name": "e/f", "html_url": "https://gitee.com/e/f", "stargazers_count": 7}],
        "meu-git.local": {"data": [{"full_name": "x/y", "html_url": "http://meu-git.local/x/y"}]},
    })
    by = {f.name: f for f in forges.FORGES}
    gh = forges.search(by["GitHub"], "python pyside6", session=http)[0]
    assert (gh.name, gh.stars, gh.license, gh.updated) == ("a/b", 10, "MIT", "2026-01-02")
    assert forges.search(by["GitLab"], "q", session=http)[0].stars == 3
    assert forges.search(by["Codeberg"], "q", session=http)[0].name == "c/d"
    assert forges.search(by["Gitee"], "q", session=http)[0].forge == "Gitee"
    own = next(f for f in forges.FORGES if f.name.startswith("Forgejo"))
    assert forges.search(own, "q", session=http) == []
    assert forges.search(own, "q", session=http, self_hosted_url="http://meu-git.local/")[0].name == "x/y"
    assert forges.search(by["Sourcehut"], "q", session=http) == []
    assert forges.web_link(by["Sourcehut"], "a b") == "https://sr.ht/projects?search=a+b"
    assert forges.web_link(by["Azure Repos"], "a") is None


def test_suggest_query():
    assert forges.suggest_query("Python / Node.js") == "python node.js"
    assert forges.suggest_query("desconhecido", "ui") == "app ui"


# ------------------------------------------------------------------ estado salvo

def test_state_roundtrip_and_interrupted_task_returns_to_queue(tmp_path):
    st = ProjectState(provider="local", model="qwen", chat_html="<p>oi</p>",
                      messages=[{"role": "user", "content": "crie o login"}],
                      plan=[{"text": "Criar tela", "status": "em_andamento"}],
                      queue=[QueueTask("feita", "concluida"), QueueTask("rodando", "executando"),
                             QueueTask("próxima")],
                      activity=[(1.0, "ok", "Projeto aberto")])
    save_state(tmp_path, st)
    assert state_path(tmp_path).exists()
    back = load_state(tmp_path)
    assert back.chat_html == "<p>oi</p>" and back.model == "qwen" and back.messages == st.messages
    assert [t.status for t in back.queue] == ["concluida", "pendente", "pendente"]
    assert [t.text for t in back.pending_tasks()] == ["rodando", "próxima"]
    assert back.activity == [(1.0, "ok", "Projeto aberto")]
    assert "2 pendente" in back.summary()
    text = resume_prompt(back)
    assert "Criar tela" in text and "crie o login" in text and "feita" in text


def test_state_missing_or_corrupt(tmp_path):
    assert load_state(tmp_path) is None
    state_path(tmp_path).parent.mkdir()
    state_path(tmp_path).write_text("{quebrado", encoding="utf-8")
    assert load_state(tmp_path) is None


def test_provider_messages_survive_restart():
    a = LocalProvider("http://x", "m", "SISTEMA 1")
    a.add_user("olá")
    a.messages.append({"role": "assistant", "content": "oi"})
    saved = json.loads(json.dumps(a.export_messages()))
    assert saved[0] == {"role": "user", "content": "olá"}
    b = LocalProvider("http://x", "m", "SISTEMA 2")
    b.import_messages(saved)
    assert b.messages[0]["content"] == "SISTEMA 2" and b.messages[1:] == saved


def test_anthropic_blocks_become_json():
    from fabrica.providers.base import _jsonable

    class Block:
        def model_dump(self, mode, exclude_none):
            return {"type": "text", "text": "oi"}

    assert _jsonable([{"role": "assistant", "content": [Block()]}]) == [
        {"role": "assistant", "content": [{"type": "text", "text": "oi"}]}]


# ------------------------------------------------------------------ app construído

def test_build_output_zip(tmp_path):
    assert build_output(tmp_path) is None
    (tmp_path / "dist" / "MeuApp").mkdir(parents=True)
    (tmp_path / "dist" / "MeuApp" / "MeuApp.exe").write_bytes(b"MZ")
    out = build_output(tmp_path)
    assert out == tmp_path / "dist"
    dest, count = zip_folder(out, tmp_path / "app.zip", "MeuApp")
    assert count == 1
    assert zipfile.ZipFile(dest).namelist() == ["MeuApp/MeuApp/MeuApp.exe"]
