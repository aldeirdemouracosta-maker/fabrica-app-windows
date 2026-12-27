"""Decisões locais. O binário é escolhido pelo operador, fora do projeto analisado."""
import os
from pathlib import Path
import subprocess


def decide(op, *, bad=0, repeats=0, warned=False, pending=False,
           green_mode=False, changed=False, passed=False, unread=False,
           protected=False, cached=False):
    if not 0 <= op <= 11:
        raise ValueError("Operação inválida")
    data = bytes((1, op, min(bad, 255), min(repeats, 255), bool(warned),
                  bool(pending), bool(green_mode), bool(changed), bool(passed),
                  bool(unread), bool(protected), bool(cached)))
    return _run(data)


def policy(op, *flags):
    """Operações 12–19. Campos posicionais seguem o contrato de main.rt."""
    if not 12 <= op <= 19 or len(flags) > 10:
        raise ValueError("Pacote inválido")
    return _run(bytes([1, op, *flags]) + bytes(10 - len(flags)))


def _run(data):
    expected = _reference_window(data) if data[0] == 2 else reference(data)
    binary = os.environ.get("FABRICA_RATTLE")
    if not binary:
        return expected
    if not Path(binary).is_absolute():
        raise RuntimeError("FABRICA_RATTLE exige caminho absoluto.")
    try:
        result = subprocess.run([binary], input=data, timeout=3, shell=False,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError("Falha no motor Rattle. Sessão interrompida.") from exc
    if result.returncode != expected:
        raise RuntimeError(f"Motor Rattle divergente ({result.returncode}, esperado {expected}).")
    return result.returncode


def reference(data):
    """Compatibilidade com o motor original e conferência durante a migração."""
    _, op, bad, repeats, warned, pending, green, changed, passed, unread, protected, cached = data
    if op == 12:
        valid, problems, failed, unknown, required = data[2:7]
        if not valid or problems:
            return 40
        return 41 if failed or (unknown and required) else 42
    if op == 13:
        measured, regressions, failures, gains = data[2:6]
        if not measured:
            return 43
        if regressions:
            return 44
        return 45 if failures and not gains else 46
    if op == 14:
        no_tests, missing, success = data[2:5]
        return 43 if no_tests or missing else 46 if success else 44
    if op == 15:
        enabled, ready, feedback, retried = data[2:6]
        return 47 if enabled and not ready and feedback and not retried else 48
    if op == 16:
        ready, stale, modified = data[2:5]
        return 49 if not ready else 50 if stale else 51 if modified else 52
    if op == 17:
        has_old, count = data[2:4]
        return 53 if not has_old else 54 if count > 1 else 55 if count else 56
    if op == 18:
        if max(data[2:5]) > 1:
            return 99
        return 64 | data[2] | data[3] << 1 | data[4] << 2
    if op == 19:
        return 57 if data[2] else 58 if data[3] else 59
    if op == 0:
        return 21 if bad >= 3 else 20
    if op == 10:
        return 30 if unread else 31 if green and protected else 10
    if op == 11:
        return 32 if cached and not changed else 11
    if op == 9:
        if pending:
            return 24
        if green and changed:
            return 25
        return 26 if green and not passed else 9
    if repeats >= 2:
        return 23 if warned else 22
    return op

def _reference_window(data):
    width, count = data[1:3]
    pattern = data[3:3+width]
    hits = [i+1 for i in range(count) if data[203+i:203+i+width] == pattern]
    return 98 if len(hits) > 1 else hits[0] if hits else 0


def unique_match(lines, key):
    """Localiza um trecho com recuo variável. Nunca escolhe entre duplicatas."""
    width = len(key)
    if not width or width > len(lines):
        return None
    normalized = [line.strip() for line in lines]
    if width > 200 or not os.environ.get("FABRICA_RATTLE"):
        hits = [i for i in range(len(lines)-width+1) if normalized[i:i+width] == key]
        return hits[0] if len(hits) == 1 else None
    ids = {line: i+1 for i, line in enumerate(dict.fromkeys(key))}
    pattern = bytes(ids[line] for line in key)
    source = bytes(ids.get(line, 0) for line in normalized)
    result = None
    starts = len(lines) - width + 1
    for start in range(0, starts, 96):
        count = min(96, starts-start)
        header = bytes((2, width, count)) + pattern.ljust(200, b"\0")
        packet = header + source[start:start+count+width-1]
        pos = _run(packet.ljust(512, b"\0"))
        if pos == 98 or (pos and result is not None):
            return None
        if pos:
            result = start + pos - 1
    return result
