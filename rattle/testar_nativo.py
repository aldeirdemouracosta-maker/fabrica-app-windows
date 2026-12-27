"""Teste direto do executável Linux. Não usa o caminho de compatibilidade."""
from pathlib import Path
import os
import random
import subprocess
import sys
import time

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from app.agent.rattle_policy import reference, _reference_window

binary = Path(os.environ.get("FABRICA_RATTLE", root/"bin/fabrica-agent")).resolve()
if binary.read_bytes()[:4] != b'\x7fELF':
    raise SystemExit("Arquivo não é um ELF")
rng = random.Random(20261222)
total = 0


def check(data, expected, split=False):
    global total
    with subprocess.Popen([str(binary)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE) as proc:
        if split:
            proc.stdin.write(data[:1])
            proc.stdin.flush()
            time.sleep(0.01)
            data = data[1:]
        out, err = proc.communicate(data, timeout=5)
        if proc.returncode != expected or out or err:
            raise RuntimeError((total, proc.returncode, expected, out[:100], err[:100]))
    total += 1


for op in range(20):
    for case in range(32):
        packet = bytes([1, op] + [rng.randrange(2) for _ in range(10)])
        if op < 9:
            packet = packet[:2] + bytes([case % 5, case // 5]) + packet[4:]
        check(packet, reference(packet), case == 0)
for width in (1, 2, 20, 150, 200):
    for count in (1, 8, 96):
        for offset in (None, 0, count-1):
            packet = bytearray(512)
            packet[:3] = bytes((2, width, count))
            packet[3:3+width] = bytes(range(1,width+1))
            if offset is not None:
                packet[203+offset:203+offset+width] = packet[3:3+width]
            check(packet, _reference_window(packet), True)
for data in (b'', bytes(11), bytes(12), bytes([1,20])+bytes(10),
             bytes([2])+bytes(510), bytes([2,201,1])+bytes(509),
             bytes([2,1,97])+bytes(509)):
    check(data, 99)
print(f"{total} casos diretos do executável aprovados.")
