"""Busca de projetos parecidos: sem internet (APIs simuladas)."""
import json
from datetime import datetime, timezone

import requests

from app.update.similar import (
    SimilarRepo, find_similar, fallback_profile, profile_with_ai, project_digest, relevance,
    comment_prompt,
)


def make_project(tmp_path):
    root = tmp_path / "gerador-de-faturas"
    root.mkdir()
    (root / "README.md").write_text("# Gerador de faturas\nCria faturas em PDF a partir de planilhas.")
    (root / "requirements.txt").write_text("reportlab==4.0\nopenpyxl==3.1\npytest==8\n")
    (root / "main.py").write_text("SEGREDO = 'nao deve sair'\n")
    return root


class Resp:
    def __init__(self, data, status=200):
        self._data, self.status_code = data, status

    def raise_for_status(self):
        if self.status_code != 200:
            err = requests.HTTPError(str(self.status_code))
            err.response = self
            raise err

    def json(self):
        return self._data


class FakeAPIs:
    def __init__(self, github_status=200):
        self.calls = []
        self.github_status = github_status

    def get(self, url, params=None, **kw):
        self.calls.append((url, params))
        if "api.github.com" in url:
            return Resp({"items": [
                {"full_name": "ana/invoice-pdf", "html_url": "https://github.com/ana/invoice-pdf",
                 "description": "Generate invoice PDF from spreadsheets", "stargazers_count": 850,
                 "license": {"spdx_id": "MIT"}, "pushed_at": "2026-09-01T00:00:00Z", "language": "Python"},
                {"full_name": "velho/pdf-tools", "html_url": "https://github.com/velho/pdf-tools",
                 "description": "misc", "stargazers_count": 5000, "license": None,
                 "pushed_at": "2019-01-01T00:00:00Z", "language": "Python"},
            ]}, self.github_status)
        if "gitlab.com" in url:
            return Resp([{"path_with_namespace": "grupo/faturas", "web_url": "https://gitlab.com/grupo/faturas",
                          "description": "invoice generator", "star_count": 12,
                          "last_activity_at": "2026-08-01T00:00:00Z"}])
        if "codeberg.org" in url:
            return Resp({"data": [{"full_name": "x/invoice", "html_url": "https://codeberg.org/x/invoice",
                                   "description": "invoice pdf", "stars_count": 3,
                                   "updated_at": "2026-07-01T00:00:00Z", "licenses": ["GPL-3.0"]}]})
        return Resp({}, 404)


def ai_ok(prompt, schema):
    assert "SEGREDO" not in prompt  # código-fonte não vai para a IA nem para as buscas
    return json.dumps({"description": "Gera faturas em PDF", "keywords": ["invoice", "pdf", "spreadsheet"],
                       "language": "Python"})


def test_digest_has_readme_and_deps_but_no_code(tmp_path):
    root = make_project(tmp_path)
    digest = project_digest(root)
    assert "Gerador de faturas" in digest and "reportlab" in digest
    assert "SEGREDO" not in digest


def test_ai_profile_and_fallback(tmp_path):
    root = make_project(tmp_path)
    prof = profile_with_ai(root, ai_ok)
    assert prof.from_ai and prof.keywords == ["invoice", "pdf", "spreadsheet"]
    broken = profile_with_ai(root, lambda p, s: "não é json")
    assert not broken.from_ai and "reportlab" in broken.keywords
    assert fallback_profile(root).language == "Python"


def test_find_similar_merges_sources_and_ranks(tmp_path):
    root = make_project(tmp_path)
    apis = FakeAPIs()
    res = find_similar(root, ai_ok, session=apis)
    names = [r.name for r in res.repos]
    assert set(names) == {"ana/invoice-pdf", "velho/pdf-tools", "grupo/faturas", "x/invoice"}
    assert names[0] == "ana/invoice-pdf"          # relevante, popular e ativo
    assert names.index("velho/pdf-tools") > 0      # muitas estrelas, mas parado e pouco relevante
    assert res.repos[0].license == "MIT"
    sent = " ".join(str(p) for _, p in apis.calls)
    assert "invoice" in sent and "SEGREDO" not in sent
    assert not res.errors
    assert "ana/invoice-pdf" in comment_prompt(res)


def test_rate_limited_source_is_reported_not_fatal(tmp_path):
    res = find_similar(make_project(tmp_path), ai_ok, session=FakeAPIs(github_status=403))
    assert any("GitHub: HTTP 403" in e and "limite" in e for e in res.errors)
    assert {r.source for r in res.repos} == {"GitLab", "Codeberg"}


def test_relevance_prefers_keyword_match_and_recent():
    now = datetime(2026, 10, 1, tzinfo=timezone.utc)
    a = SimilarRepo("GitHub", "invoice-pdf", "u1", "invoice", 10, updated="2026-09-01T00:00:00Z")
    b = SimilarRepo("GitHub", "other", "u2", "", 10, updated="2018-01-01T00:00:00Z")
    assert relevance(a, ["invoice", "pdf"], now) > relevance(b, ["invoice", "pdf"], now)
