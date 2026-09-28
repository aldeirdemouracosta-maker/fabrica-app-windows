
from __future__ import annotations
import re

PATTERNS = [
    ("OPENAI_KEY", re.compile(r"\bsk-[A-Za-z0-9_\-]{16,}\b")),
    ("GENERIC_API_KEY", re.compile(r"(?i)\b(api[_\- ]?key|token|secret)\s*[:=]\s*['\"]?([A-Za-z0-9_\-\.]{12,})")),
    ("BEARER", re.compile(r"(?i)\bBearer\s+[A-Za-z0-9_\-\.]{12,}")),
    ("AWS_ACCESS", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("GITHUB_TOKEN", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b")),
    ("GOOGLE_API_KEY", re.compile(r"\bAIza[0-9A-Za-z_\-]{30,}\b")),
    ("JWT", re.compile(r"\beyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\b")),
    ("PRIVATE_KEY", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----[\s\S]*?-----END (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
]

def redact_secrets(text: str) -> tuple[str, list[str]]:
    found = []
    out = text

    for name, pattern in PATTERNS:
        matches = list(pattern.finditer(out))
        if not matches:
            continue
        found.append(name)

        if name == "GENERIC_API_KEY":
            def repl(m):
                return f"{m.group(1)}=[REDACTED]"
            out = pattern.sub(repl, out)
        else:
            out = pattern.sub("[REDACTED]", out)

    return out, sorted(set(found))
