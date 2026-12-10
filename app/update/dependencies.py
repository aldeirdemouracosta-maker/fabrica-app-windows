"""Dependências do projeto: versões novas e falhas de segurança conhecidas.

Lê os manifestos mais comuns, consulta o registro de cada ecossistema pela
última versão e o OSV.dev (base aberta de vulnerabilidades, sem chave) pelas
falhas da versão em uso. Só a versão exata em uso é enviada ao OSV; nada do
código do projeto sai da máquina.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
import json
import re
import subprocess
import tomllib
from urllib.parse import quote

import requests

from app.update.versions import is_newer, is_prerelease

TIMEOUT = 10
OSV_BATCH = "https://api.osv.dev/v1/querybatch"
OSV_VULN = "https://api.osv.dev/v1/vulns/{}"
USER_AGENT = "Fabrica-App (verificador de dependencias)"


@dataclass
class Vulnerability:
    id: str
    summary: str = ""
    fixed: list[str] = field(default_factory=list)


@dataclass
class Dependency:
    name: str
    ecosystem: str          # PyPI | npm | crates.io | Go
    spec: str               # como está no manifesto
    file: str               # manifesto (relativo ao projeto)
    current: str | None = None   # versão em uso, se conhecida
    latest: str | None = None
    vulns: list[Vulnerability] = field(default_factory=list)
    error: str = ""

    @property
    def outdated(self) -> bool:
        return bool(self.current and self.latest and is_newer(self.latest, self.current))


# ----- leitura dos manifestos -----

_REQ_LINE = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*(\[[^\]]*\])?\s*(.*)$")


def _py_requirement(line: str, file: str) -> Dependency | None:
    line = line.split("#", 1)[0].split(";", 1)[0].strip()
    if not line or line.startswith(("-", "git+", "http")):
        return None
    m = _REQ_LINE.match(line)
    if not m:
        return None
    name, spec = m.group(1), (m.group(3) or "").strip()
    pinned = re.match(r"^==\s*([\w.+!-]+)$", spec)
    return Dependency(name, "PyPI", spec or "*", file, current=pinned.group(1) if pinned else None)


def parse_manifests(root: Path) -> list[Dependency]:
    root = Path(root)
    deps: list[Dependency] = []
    for req in sorted(root.glob("requirements*.txt")):
        for line in req.read_text(encoding="utf-8", errors="replace").splitlines():
            d = _py_requirement(line, req.name)
            if d:
                deps.append(d)
    pyproject = root / "pyproject.toml"
    if pyproject.is_file():
        try:
            data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
            for line in data.get("project", {}).get("dependencies", []):
                d = _py_requirement(line, "pyproject.toml")
                if d:
                    deps.append(d)
        except tomllib.TOMLDecodeError:
            pass
    package = root / "package.json"
    if package.is_file():
        try:
            data = json.loads(package.read_text(encoding="utf-8"))
            for section in ("dependencies", "devDependencies"):
                for name, spec in (data.get(section) or {}).items():
                    exact = re.match(r"^\d+\.\d+\.\d+$", str(spec))
                    deps.append(Dependency(name, "npm", str(spec), "package.json",
                                           current=str(spec) if exact else None))
        except json.JSONDecodeError:
            pass
    cargo = root / "Cargo.toml"
    if cargo.is_file():
        try:
            data = tomllib.loads(cargo.read_text(encoding="utf-8"))
            for name, spec in (data.get("dependencies") or {}).items():
                ver = spec if isinstance(spec, str) else (spec or {}).get("version", "")
                if ver:
                    deps.append(Dependency(name, "crates.io", ver, "Cargo.toml"))
        except tomllib.TOMLDecodeError:
            pass
    gomod = root / "go.mod"
    if gomod.is_file():
        for m in re.finditer(r"^\s*(?:require\s+)?([\w.\-/]+\.[\w.\-/]+)\s+(v[\w.\-+]+)",
                             gomod.read_text(encoding="utf-8", errors="replace"), re.M):
            deps.append(Dependency(m.group(1), "Go", m.group(2), "go.mod", current=m.group(2)))
    return deps


def fill_installed_versions(root: Path, deps: list[Dependency]):
    """Completa a versão em uso: venv do projeto (pip) e package-lock.json."""
    root = Path(root)
    py = next((root / p for p in (".venv/bin/python", "venv/bin/python",
                                  ".venv/Scripts/python.exe", "venv/Scripts/python.exe")
               if (root / p).exists()), None)
    if py and any(d.ecosystem == "PyPI" and not d.current for d in deps):
        try:
            out = subprocess.run([str(py), "-m", "pip", "list", "--format=json"],
                                 capture_output=True, text=True, timeout=60).stdout
            installed = {_norm(x["name"]): x["version"] for x in json.loads(out or "[]")}
            for d in deps:
                if d.ecosystem == "PyPI" and not d.current:
                    d.current = installed.get(_norm(d.name))
        except (OSError, subprocess.SubprocessError, ValueError):
            pass
    lock = root / "package-lock.json"
    if lock.is_file():
        try:
            packages = json.loads(lock.read_text(encoding="utf-8")).get("packages", {})
            for d in deps:
                if d.ecosystem == "npm" and not d.current:
                    d.current = (packages.get(f"node_modules/{d.name}") or {}).get("version")
        except (ValueError, OSError):
            pass


def _norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


# ----- consultas online -----

def latest_version(dep: Dependency, session=requests) -> str | None:
    headers = {"User-Agent": USER_AGENT}
    if dep.ecosystem == "PyPI":
        r = session.get(f"https://pypi.org/pypi/{quote(dep.name)}/json", timeout=TIMEOUT, headers=headers)
        r.raise_for_status()
        info = r.json()
        latest = info["info"]["version"]
        if is_prerelease(latest):  # prefere a última versão final
            finals = [v for v, files in info.get("releases", {}).items() if files and not is_prerelease(v)]
            if finals:
                from app.update.versions import version_key
                latest = max(finals, key=version_key)
        return latest
    if dep.ecosystem == "npm":
        r = session.get(f"https://registry.npmjs.org/{quote(dep.name, safe='@')}/latest",
                        timeout=TIMEOUT, headers=headers)
        r.raise_for_status()
        return r.json().get("version")
    if dep.ecosystem == "crates.io":
        r = session.get(f"https://crates.io/api/v1/crates/{quote(dep.name)}", timeout=TIMEOUT, headers=headers)
        r.raise_for_status()
        return r.json()["crate"].get("max_stable_version")
    if dep.ecosystem == "Go":
        module = re.sub(r"[A-Z]", lambda m: "!" + m.group(0).lower(), dep.name)
        r = session.get(f"https://proxy.golang.org/{module}/@latest", timeout=TIMEOUT, headers=headers)
        r.raise_for_status()
        return r.json().get("Version")
    return None


def query_vulnerabilities(deps: list[Dependency], session=requests, max_details: int = 30):
    """Consulta o OSV.dev em lote para as dependências com versão conhecida."""
    known = [d for d in deps if d.current]
    if not known:
        return
    payload = {"queries": [
        {"package": {"name": d.name, "ecosystem": d.ecosystem}, "version": d.current.lstrip("v")
         if d.ecosystem != "Go" else d.current}
        for d in known
    ]}
    r = session.post(OSV_BATCH, json=payload, timeout=TIMEOUT * 2)
    r.raise_for_status()
    details_left = max_details
    for dep, res in zip(known, r.json().get("results", [])):
        for v in res.get("vulns") or []:
            vuln = Vulnerability(v["id"])
            if details_left > 0:
                details_left -= 1
                try:
                    vuln = _vuln_details(v["id"], dep, session)
                except (requests.RequestException, ValueError, KeyError):
                    pass
            dep.vulns.append(vuln)


def _vuln_details(vuln_id: str, dep: Dependency, session) -> Vulnerability:
    r = session.get(OSV_VULN.format(vuln_id), timeout=TIMEOUT)
    r.raise_for_status()
    data = r.json()
    fixed = []
    for aff in data.get("affected", []):
        if _norm(aff.get("package", {}).get("name", "")) != _norm(dep.name):
            continue
        for rng in aff.get("ranges", []):
            fixed += [e["fixed"] for e in rng.get("events", []) if "fixed" in e]
    summary = data.get("summary") or (data.get("details") or "")[:200]
    return Vulnerability(vuln_id, summary, sorted(set(fixed)))


def check_dependencies(root: Path, session=requests) -> list[Dependency]:
    deps = parse_manifests(root)
    if not deps:
        return []
    fill_installed_versions(root, deps)

    def fetch(dep):
        try:
            dep.latest = latest_version(dep, session)
        except (requests.RequestException, ValueError, KeyError) as e:
            dep.error = f"registro indisponível: {e.__class__.__name__}"

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(fetch, deps))
    try:
        query_vulnerabilities(deps, session)
    except (requests.RequestException, ValueError) as e:
        for d in deps:
            d.error = d.error or f"OSV indisponível: {e.__class__.__name__}"
    return deps
