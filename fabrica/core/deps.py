"""
Dependências do projeto: versões atuais x mais recentes (PyPI / npm) e
vulnerabilidades conhecidas (OSV.dev — base pública do Google, sem chave).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import requests

TIMEOUT = 10


@dataclass
class Dependency:
    name: str
    ecosystem: str          # PyPI | npm
    spec: str               # como está no manifesto (ex.: ">=2.0,<3", "^18.2.0")
    manifest: str
    pinned: str | None = None   # versão concreta, se dá para saber
    latest: str | None = None
    license: str | None = None
    vulns: list[dict] = field(default_factory=list)
    error: str | None = None

    @property
    def outdated(self) -> bool:
        """Versão fixa antiga, ou faixa que não alcança a nova versão principal (ex.: ^1.2 com 2.0 lançada).
        Faixas abertas (>=) já instalam a mais recente."""
        if not (self.pinned and self.latest and _vkey(self.pinned) < _vkey(self.latest)):
            return False
        spec = self.spec.strip()
        if re.match(r"^(==|v?\d)", spec):
            return True
        return not spec.startswith(">") and _vkey(self.pinned)[0] < _vkey(self.latest)[0]


def _vkey(v: str) -> tuple:
    nums = [int(x) for x in re.findall(r"\d+", v)[:4]]
    return tuple(nums + [0] * (4 - len(nums)))  # "3.0" == "3.0.0"


def _pinned_from_spec(spec: str) -> str | None:
    m = re.search(r"(?:==|~=|>=|\^|~|=)?\s*v?(\d+(?:\.\d+){0,3})", spec or "")
    return m.group(1) if m else None


def read_dependencies(root: Path) -> list[Dependency]:
    root = Path(root)
    deps: list[Dependency] = []
    req = root / "requirements.txt"
    if req.exists():
        for line in req.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = line.split("#")[0].strip()
            if not line or line.startswith(("-", "git+", "http")):
                continue
            m = re.match(r"([A-Za-z0-9_.\-]+)(\[.*?\])?\s*(.*)", line)
            if m:
                spec = m.group(3).strip()
                deps.append(Dependency(m.group(1), "PyPI", spec or "(qualquer)", "requirements.txt",
                                       _pinned_from_spec(spec)))
    pkg = root / "package.json"
    if pkg.exists():
        try:
            data = json.loads(pkg.read_text(encoding="utf-8"))
        except ValueError:
            data = {}
        for section in ("dependencies", "devDependencies"):
            for name, spec in (data.get(section) or {}).items():
                if isinstance(spec, str) and not spec.startswith(("file:", "link:", "git", "http", "workspace:")):
                    deps.append(Dependency(name, "npm", spec, "package.json", _pinned_from_spec(spec)))
    return deps


def fetch_latest(dep: Dependency, session=None) -> Dependency:
    http = session or requests
    try:
        if dep.ecosystem == "PyPI":
            r = http.get(f"https://pypi.org/pypi/{dep.name}/json", timeout=TIMEOUT)
            r.raise_for_status()
            info = r.json()["info"]
            dep.latest = info.get("version")
            dep.license = (info.get("license_expression") or info.get("license") or "")[:40] or None
        else:
            r = http.get(f"https://registry.npmjs.org/{dep.name}/latest", timeout=TIMEOUT)
            r.raise_for_status()
            info = r.json()
            dep.latest = info.get("version")
            lic = info.get("license")
            dep.license = lic if isinstance(lic, str) else None
    except Exception as e:  # sem internet, pacote privado...
        dep.error = f"não consultado ({type(e).__name__})"
    return dep


def check_vulnerabilities(deps: list[Dependency], session=None) -> None:
    """Consulta o OSV.dev em lote; preenche dep.vulns com {id, link}."""
    http = session or requests
    targets = [d for d in deps if d.pinned]
    if not targets:
        return
    queries = [{"package": {"name": d.name, "ecosystem": d.ecosystem}, "version": d.pinned} for d in targets]
    r = http.post("https://api.osv.dev/v1/querybatch", json={"queries": queries}, timeout=TIMEOUT * 2)
    r.raise_for_status()
    for dep, result in zip(targets, r.json().get("results", [])):
        dep.vulns = [{"id": v["id"], "link": f"https://osv.dev/vulnerability/{v['id']}"}
                     for v in (result or {}).get("vulns", []) if "id" in v]


def analyze(root: Path, progress=lambda msg: None, session=None) -> tuple[list[Dependency], str | None]:
    deps = read_dependencies(root)
    for i, dep in enumerate(deps, 1):
        progress(f"Consultando {dep.name} ({i}/{len(deps)})")
        fetch_latest(dep, session)
    vuln_error = None
    try:
        progress("Consultando vulnerabilidades conhecidas (OSV.dev)")
        check_vulnerabilities(deps, session)
    except Exception as e:
        vuln_error = f"Não consegui consultar o OSV.dev: {type(e).__name__}"
    return deps, vuln_error
