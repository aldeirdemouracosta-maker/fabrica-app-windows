"""
Avisos de terceiros: as bibliotecas de código aberto que vão dentro do Fábrica App, com a licença
de cada uma e o texto completo da licença quando o pacote o traz.

Gerado no build (packaging/gerar_avisos.py) a partir do que está realmente instalado, para a
lista nunca ficar desatualizada. Cumpre, entre outras, a LGPL do Qt/PySide6.
"""

from __future__ import annotations

import re
import sys
from importlib import metadata
from pathlib import Path

# Pacotes do app (requirements.txt); as dependências deles entram automaticamente.
ROOTS = ("PySide6", "anthropic", "requests", "psutil", "keyring")
# Ferramentas só de desenvolvimento: não vão no executável.
DEV_ONLY = {"pytest", "pyinstaller", "pyinstaller-hooks-contrib", "pluggy", "iniconfig", "pygments",
            "altgraph", "pefile", "setuptools", "pip", "wheel", "packaging"}
LICENSE_FILE = re.compile(r"(^|/)(licen[cs]e|copying|notice|authors)[^/]*$", re.I)

QT_LGPL = """\
Qt for Python (PySide6, shiboken6) e Qt — The Qt Company Ltd.
Licença: GNU Lesser General Public License v3 (LGPL-3.0).

O Fábrica App usa o Qt de forma dinâmica: as bibliotecas do Qt e do PySide6 ficam como arquivos
separados na pasta de instalação (subpasta _internal\\PySide6) e podem ser substituídas pelo
usuário por versões compatíveis. O código-fonte do Qt está em https://download.qt.io e
https://code.qt.io; o do Qt for Python em https://code.qt.io/cgit/pyside/pyside-setup.git.
Os textos completos da LGPL-3.0 e da GPL-3.0 estão nos arquivos LGPL-3.0.txt e GPL-3.0.txt que
acompanham o app (e em https://www.gnu.org/licenses/lgpl-3.0.html e /gpl-3.0.html).
"""

STATIC = """\
Python — Python Software Foundation. Licença: PSF License Agreement (PSF-2.0).
https://docs.python.org/3/license.html

PyInstaller (carregador do executável) — Licença: GPL-2.0 com exceção para o bootloader, que
permite distribuir programas empacotados sob qualquer licença. https://pyinstaller.org/en/stable/license.html

Inno Setup (instalador) — Jordan Russell e Martijn Laan. Licença: Inno Setup License.
https://jrsoftware.org/files/is/license.txt
"""


def _norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _requires(dist: metadata.Distribution) -> list[str]:
    try:  # avalia direito "; sys_platform == 'win32'", "; python_version < '3.11'" e extras
        from packaging.requirements import Requirement
    except ImportError:
        return _requires_simple(dist)
    out = []
    for raw in dist.requires or []:
        req = Requirement(raw)
        if req.marker is None or req.marker.evaluate({"extra": ""}):
            out.append(req.name)
    return out


def _requires_simple(dist: metadata.Distribution) -> list[str]:
    out = []
    for req in dist.requires or []:
        if "extra ==" in req:
            continue
        cond = req.split(";", 1)
        if len(cond) > 1 and "sys_platform" in cond[1]:
            want_win = "win32" in cond[1]
            negated = "!=" in cond[1]
            if (sys.platform == "win32") != (want_win != negated):
                continue
        name = re.split(r"[\s<>=!~\[(;]", cond[0].strip(), maxsplit=1)[0]
        if name:
            out.append(name)
    return out


def collect(roots=ROOTS) -> list[metadata.Distribution]:
    """Os pacotes de `roots` e todas as dependências deles que estão instaladas."""
    seen: dict[str, metadata.Distribution] = {}
    todo = list(roots)
    while todo:
        name = todo.pop()
        key = _norm(name)
        if key in seen or key in DEV_ONLY:
            continue
        try:
            dist = metadata.distribution(name)
        except metadata.PackageNotFoundError:
            continue
        seen[key] = dist
        todo += _requires(dist)
    return sorted(seen.values(), key=lambda d: _norm(d.metadata["Name"]))


def license_of(dist: metadata.Distribution) -> str:
    md = dist.metadata
    expr = md.get("License-Expression")
    if expr:
        return expr
    classifiers = [c.split("::")[-1].strip() for c in md.get_all("Classifier") or [] if c.startswith("License ::")]
    if classifiers:
        return ", ".join(dict.fromkeys(classifiers))
    lic = (md.get("License") or "").strip()
    return lic.splitlines()[0][:80] if lic else "ver texto da licença"


def _license_texts(dist: metadata.Distribution) -> list[tuple[str, str]]:
    texts = []
    for f in dist.files or []:
        if LICENSE_FILE.search(str(f)):
            try:
                text = Path(dist.locate_file(f)).read_text(encoding="utf-8", errors="replace").strip()
            except OSError:
                continue
            if text:
                texts.append((Path(str(f)).name, text))
    return texts


def build(roots=ROOTS) -> str:
    dists = collect(roots)
    lines = ["FÁBRICA APP — AVISOS DE TERCEIROS", "",
             "O Fábrica App é software proprietário de Aldeir de Moura Costa (veja LICENCA.txt).",
             "Ele inclui os componentes de código aberto abaixo, cada um sob a sua própria licença.",
             "Essas licenças valem para os respectivos componentes e prevalecem sobre a LICENCA.txt",
             "no que se refere a eles.", platform_note(), "", "=" * 78, "",
             QT_LGPL if "PySide6" in roots else "", STATIC, "=" * 78,
             "RESUMO", "=" * 78]
    for d in dists:
        md = d.metadata
        home = md.get("Home-page") or next((u.split(",", 1)[-1].strip() for u in md.get_all("Project-URL") or []), "")
        lines.append(f"- {md['Name']} {d.version} — {license_of(d)}" + (f" — {home}" if home else ""))
    lines += ["", "=" * 78, "TEXTOS DAS LICENÇAS", "=" * 78]
    for d in dists:
        texts = _license_texts(d)
        if not texts:
            continue
        lines += ["", "-" * 78, f"{d.metadata['Name']} {d.version}", "-" * 78]
        for fname, text in texts:
            lines += [f"[{fname}]", text, ""]
    return "\n".join(lines) + "\n"


def platform_note() -> str:
    return (f"Lista gerada no build ({sys.platform}, Python {sys.version.split()[0]}); "
            "vale para o instalador gerado junto com ela.")


def write(dest: Path, roots=ROOTS) -> Path:
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(build(roots), encoding="utf-8")
    return dest
