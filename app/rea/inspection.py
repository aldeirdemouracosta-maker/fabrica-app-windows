"""Inspeção inicial e não destrutiva de imagens de jogos BIN/CUE/ISO."""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

SUPPORTED = {".cue", ".bin", ".iso"}
CUE_FILE = re.compile(r'^\s*FILE\s+(?:"([^"]+)"|(\S+))\s+(\S+)\s*$', re.I)
CUE_TRACK = re.compile(r'^\s*TRACK\s+(\d+)\s+(\S+)\s*$', re.I)
CUE_INDEX = re.compile(r'^\s*INDEX\s+(\d+)\s+(\d{2}:\d{2}:\d{2})\s*$', re.I)


def inspect_game_image(path: str | Path) -> dict:
    """Devolve metadados verificáveis, sem abrir imagem inteira nem alterar arquivos."""
    source = Path(path).expanduser().resolve()
    if not source.is_file() or source.suffix.lower() not in SUPPORTED:
        raise ValueError("Selecione um arquivo CUE, BIN ou ISO existente.")
    result = {
        "status": "inspecionado",
        "name": source.name,
        "format": source.suffix.lower().lstrip(".").upper(),
        "size_bytes": source.stat().st_size,
        "read_only": True,
        "tracks": [],
        "referenced_files": [],
        "warnings": [],
    }
    if source.suffix.lower() != ".cue":
        with source.open("rb") as stream:
            result["first_16_bytes_hex"] = stream.read(16).hex()
        result["warnings"].append(
            "Metadados básicos apenas: ainda não há leitor de setores, ISO 9660 ou MIPS."
        )
        return result

    if source.stat().st_size > 1024 * 1024:
        raise ValueError("CUE maior que 1 MiB: revisão manual necessária.")
    cue_bytes = source.read_bytes()
    result["sha256_cue"] = hashlib.sha256(cue_bytes).hexdigest()
    contents = cue_bytes.decode("utf-8-sig", errors="replace")
    current_file = None
    for line_no, line in enumerate(contents.splitlines(), 1):
        if match := CUE_FILE.match(line):
            name = match.group(1) or match.group(2)
            relative = Path(name.replace("\\", "/"))
            if relative.is_absolute() or ".." in relative.parts or re.match(r"^[A-Za-z]:", name):
                result["warnings"].append(f"Linha {line_no}: referência fora da pasta recusada.")
                current_file = None
                continue
            referenced = (source.parent / relative).resolve()
            if source.parent not in referenced.parents:
                result["warnings"].append(f"Linha {line_no}: referência fora da pasta recusada.")
                current_file = None
                continue
            current_file = relative.as_posix()
            result["referenced_files"].append({
                "name": current_file,
                "exists": referenced.is_file(),
                "size_bytes": referenced.stat().st_size if referenced.is_file() else None,
            })
        elif match := CUE_TRACK.match(line):
            result["tracks"].append({
                "number": int(match.group(1)),
                "mode": match.group(2),
                "file": current_file,
                "indexes": [],
            })
        elif match := CUE_INDEX.match(line):
            if result["tracks"]:
                result["tracks"][-1]["indexes"].append({
                    "number": int(match.group(1)), "position": match.group(2)
                })
            else:
                result["warnings"].append(f"Linha {line_no}: INDEX sem TRACK.")
    if not result["tracks"]:
        result["warnings"].append("Nenhuma trilha TRACK reconhecida no CUE.")
    return result
