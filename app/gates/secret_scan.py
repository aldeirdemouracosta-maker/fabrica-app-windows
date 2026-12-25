"""Detecção local de segredos no código-fonte para o gate ``security_check``.

Objetivo: achar chaves/tokens/senhas literais gravados em arquivos do projeto, sem rede e SEM nunca
reproduzir o valor encontrado (só arquivo, linha e tipo). Heurística de alta precisão: prefere deixar
passar um segredo exótico a reprovar um projeto por falso positivo.

Para silenciar um falso positivo, ponha ``fabrica:allow-secret`` em um comentário na mesma linha.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from app.core.project_files import iter_project_files

MAX_FILE_BYTES = 512 * 1024
MAX_LINE_CHARS = 2000          # linhas gigantes (minificadas/bundles) não são varridas
MAX_FINDINGS = 100
ALLOW_MARKER = "fabrica:allow-secret"

# Formatos com prefixo próprio: confiáveis sozinhos.
TOKEN_PATTERNS = [
    ("OPENAI_KEY", re.compile(r"\bsk-[A-Za-z0-9_\-]{20,}")),
    ("AWS_ACCESS_KEY", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("GITHUB_TOKEN", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b")),
    ("GOOGLE_API_KEY", re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b")),
    ("SLACK_TOKEN", re.compile(r"\bxox[abprs]-[A-Za-z0-9\-]{10,}")),
    ("STRIPE_LIVE_KEY", re.compile(r"\b[sr]k_live_[A-Za-z0-9]{16,}")),
    ("JWT", re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}")),
    ("PRIVATE_KEY", re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY(?: BLOCK)?-----")),
]

_KEY_NAME = r"(?:api[_\-]?key|apikey|secret(?:[_\-]?key)?|(?:access|auth|bearer|refresh)[_\-]?token|token|password|passwd|senha|private[_\-]?key|client[_\-]?secret)"
# Atribuição a um nome sensível. Em código exige valor entre aspas; em .env/ini/yaml aceita sem aspas.
_QUOTED = re.compile(rf"(?i)\b[\w.\-]*{_KEY_NAME}[\w.\-]*['\"]?\s*[:=]\s*(['\"])([^'\"\s]{{12,}})\1")
_BARE = re.compile(rf"(?im)^\s*(?:export\s+)?[\w.\-]*{_KEY_NAME}[\w.\-]*\s*[:=]\s*([^\s'\"#]{{12,}})\s*$")
_BARE_SUFFIXES = {".env", ".ini", ".cfg", ".conf", ".properties", ".yaml", ".yml", ".toml"}

_PLACEHOLDER_WORDS = ("example", "exemplo", "your", "seu_", "sua_", "changeme", "change_me", "placeholder",
                      "xxxx", "****", "dummy", "fake", "sample", "todo", "replace", "insert", "token_here",
                      "password", "secret_key_here", "redacted", "<", ">", "${", "{{", "%(", "os.environ",
                      "getenv", "process.env", "env(", "config(", "settings.")


@dataclass(frozen=True)
class SecretFinding:
    path: str
    line: int
    kind: str

    def describe(self) -> str:
        return f"{self.path}:{self.line}: possível segredo ({self.kind})"


def _looks_like_secret(value: str) -> bool:
    low = value.lower()
    if any(w in low for w in _PLACEHOLDER_WORDS):
        return False
    if len(set(value)) < 6:                      # "aaaaaaaaaaaa", "000000000000"
        return False
    has_alpha = any(c.isalpha() for c in value)
    has_digit = any(c.isdigit() for c in value)
    return has_alpha and has_digit and not value.startswith(("http://", "https://", "/", "./", "../"))


def _is_text(path: Path) -> bool:
    try:
        with path.open("rb") as fh:
            return b"\0" not in fh.read(4096)
    except OSError:
        return False


def scan_text(text: str, rel: str, bare_ok: bool = False) -> list[SecretFinding]:
    findings = []
    for number, line in enumerate(text.splitlines(), 1):
        if len(line) > MAX_LINE_CHARS or ALLOW_MARKER in line:
            continue
        hit = None
        for kind, pattern in TOKEN_PATTERNS:
            if pattern.search(line):
                hit = kind
                break
        if hit is None:
            m = _QUOTED.search(line)
            if m and _looks_like_secret(m.group(2)):
                hit = "VALOR_LITERAL_EM_CAMPO_SENSIVEL"
            elif bare_ok:
                m = _BARE.match(line)
                if m and _looks_like_secret(m.group(1)):
                    hit = "VALOR_EM_ARQUIVO_DE_CONFIGURACAO"
        if hit:
            findings.append(SecretFinding(rel, number, hit))
    return findings


def scan_project(root: Path, max_findings: int = MAX_FINDINGS) -> list[SecretFinding]:
    root = Path(root)
    findings: list[SecretFinding] = []
    for p in iter_project_files(root):
        name = p.name.lower()
        if name.endswith((".example", ".sample", ".template")):
            continue  # modelos de configuração (.env.example etc.) não carregam segredos reais
        try:
            if p.stat().st_size > MAX_FILE_BYTES:
                continue
        except OSError:
            continue
        if not _is_text(p):
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        bare_ok = p.suffix.lower() in _BARE_SUFFIXES or name.startswith(".env")
        findings.extend(scan_text(text, p.relative_to(root).as_posix(), bare_ok))
        if len(findings) >= max_findings:
            return findings[:max_findings]
    return findings
