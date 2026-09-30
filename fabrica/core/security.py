"""
Análise de segurança local: segredos expostos e padrões de código arriscados.
(Vulnerabilidades de dependências ficam em deps.py, via OSV.dev.)
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

from fabrica.core.checks import scan_secrets
from fabrica.core.workspace import EXPORT_SKIP

CODE_EXT = {".py", ".js", ".mjs", ".ts", ".tsx", ".jsx", ".html", ".htm", ".php", ".java", ".cs", ".go", ".rb"}


@dataclass
class Finding:
    severity: str      # ALTA | MÉDIA | BAIXA
    category: str
    path: str
    line: int
    message: str


# (regex, extensões, severidade, categoria, explicação)
RULES = [
    (r"\beval\s*\(", CODE_EXT - {".html", ".htm"}, "ALTA", "Execução dinâmica",
     "eval() executa texto como código; se o texto vier do usuário, permite ataques."),
    (r"\bexec\s*\(", {".py"}, "ALTA", "Execução dinâmica", "exec() executa texto como código Python."),
    (r"new\s+Function\s*\(", {".js", ".mjs", ".ts", ".tsx", ".jsx", ".html", ".htm"}, "ALTA",
     "Execução dinâmica", "new Function() equivale a eval()."),
    (r"\.innerHTML\s*=(?!=)", {".js", ".mjs", ".ts", ".tsx", ".jsx", ".html", ".htm"}, "MÉDIA", "XSS",
     "innerHTML com dados externos permite injetar scripts; prefira textContent."),
    (r"document\.write\s*\(", {".js", ".html", ".htm"}, "MÉDIA", "XSS", "document.write com dados externos permite XSS."),
    (r"subprocess\.[a-z_]+\([^)]*shell\s*=\s*True", {".py"}, "ALTA", "Injeção de comando",
     "shell=True com texto montado permite injetar comandos."),
    (r"os\.system\s*\(", {".py"}, "MÉDIA", "Injeção de comando", "os.system roda no shell; prefira subprocess com lista."),
    (r"pickle\.loads?\s*\(", {".py"}, "MÉDIA", "Desserialização", "pickle com dados não confiáveis executa código."),
    (r"yaml\.load\s*\((?![^)]*SafeLoader)", {".py"}, "MÉDIA", "Desserialização", "use yaml.safe_load."),
    (r"verify\s*=\s*False", {".py"}, "MÉDIA", "TLS desativado", "verify=False desliga a checagem de certificado HTTPS."),
    (r"(?i)(execute|query)\s*\(\s*[\"'][^\"']*(select|insert|update|delete)[^\"']*[\"']\s*(\+|%|\.format|f[\"'])",
     CODE_EXT, "ALTA", "Injeção de SQL", "SQL montado com texto concatenado; use parâmetros."),
    (r"(?i)<script[^>]+src=[\"']http://", {".html", ".htm"}, "MÉDIA", "Conteúdo inseguro",
     "Script carregado por http:// pode ser adulterado; use https://."),
    (r"(?i)target=[\"']_blank[\"'](?![^>]*rel=[\"'][^\"']*noopener)", {".html", ".htm", ".jsx", ".tsx"}, "BAIXA",
     "Link externo", "target=_blank sem rel=\"noopener\" permite à página aberta controlar a sua."),
    (r"(?i)Access-Control-Allow-Origin[\"']?\s*[:,]\s*[\"']\*", CODE_EXT, "BAIXA", "CORS aberto",
     "CORS liberado para qualquer site."),
    (r"(?i)\bdebug\s*=\s*True", {".py"}, "BAIXA", "Modo debug", "debug=True em produção expõe detalhes internos."),
]
_COMPILED = [(re.compile(rx), exts, sev, cat, msg) for rx, exts, sev, cat, msg in RULES]


def scan_code(root: Path, limit: int = 300) -> list[Finding]:
    root = Path(root)
    out: list[Finding] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in EXPORT_SKIP]
        for fname in filenames:
            path = Path(dirpath) / fname
            ext = path.suffix.lower()
            if ext not in CODE_EXT:
                continue
            try:
                if path.stat().st_size > 1024 * 1024:
                    continue
                lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
            except OSError:
                continue
            rel = path.relative_to(root).as_posix()
            for i, line in enumerate(lines, 1):
                for rx, exts, sev, cat, msg in _COMPILED:
                    if ext in exts and rx.search(line):
                        out.append(Finding(sev, cat, rel, i, msg))
                        if len(out) >= limit:
                            return out
    return out


def full_scan(root: Path) -> list[Finding]:
    findings = [Finding("ALTA", "Segredo exposto", *_split(hit), "Senha/chave no código: mova para variável de ambiente.")
                for hit in scan_secrets(root)]
    findings += scan_code(root)
    order = {"ALTA": 0, "MÉDIA": 1, "BAIXA": 2}
    return sorted(findings, key=lambda f: (order.get(f.severity, 3), f.path, f.line))


def _split(hit: str) -> tuple[str, int]:
    path, line, _ = hit.split(":", 2)
    return path, int(line)
