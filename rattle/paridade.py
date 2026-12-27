"""Teste auxiliar Linux. C reproduz somente o corpo de decide, sem compilar Rattle."""
import ctypes
from itertools import product
from pathlib import Path
import re
import subprocess
import tempfile
import os
import sys

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from app.agent.rattle_policy import reference

source = (root / 'rattle/src/main.rt').read_text(encoding='utf-8')
body = source.split("fn decide(s: &[u8]) -> u8")[1].split("fn locate")[0]
body = re.sub(r'if ([^{}\n]+) \{', r'if (\1) {', body)
matcher = source.split("fn locate(s: &[u8]) -> u8")[1].split("fn main")[0]
matcher = re.sub(r'(if|while) ([^{}\n]+) \{', r'\1 (\2) {', matcher)
matcher = re.sub(r'let mut (\w+): usize', r'unsigned int \1', matcher)
matcher = matcher.replace('let ', 'unsigned int ').replace(' as usize', '').replace(' as u8', '')
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp)
    c = path / 'controller.c'
    c.write_text("#include <unistd.h>\nunsigned char decide(unsigned char *s)" + body +
                 "unsigned char locate(unsigned char *s)" + matcher +
                 "\nint main(void){unsigned char s[512];int n=read(0,s,512);"
                 "return n==512?locate(s):n==12?decide(s):99;}")
    for flags, name in [(['-shared','-fPIC'], 'controller.so'), ([], 'controller')]:
        subprocess.run(["gcc","-Wall","-Werror",*flags,str(c),"-o",str(path/name)],check=True)
    decide = ctypes.CDLL(str(path/'controller.so')).decide
    count = 0
    for state in product(range(20), range(5), range(4), *([range(2)]*8)):
        data = bytes([1,*state])
        if decide(data) != reference(data):
            raise RuntimeError(state)
        count += 1
    print(count, "casos equivalentes em C e Python", flush=True)
    subprocess.run([sys.executable, '-m', 'pytest', '-q', 'tests/test_agent_session.py', 'tests/test_proposal_safety.py',
                    'tests/test_rattle_policy.py'], cwd=root, check=True,
                   env=dict(os.environ, FABRICA_RATTLE=str(path/'controller')))
