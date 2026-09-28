from pathlib import Path
import tempfile
from app.gates.problem_parser import parse_problems

def test_parse_python_trace():
    with tempfile.TemporaryDirectory() as td:
        root=Path(td)
        p=parse_problems('  File "main.py", line 12\n    x =\nSyntaxError: invalid syntax','python_compile',root)
        assert p and p[0].file=='main.py' and p[0].line==12

def test_parse_generic():
    with tempfile.TemporaryDirectory() as td:
        root=Path(td)
        p=parse_problems('tests/test_x.py:7:3: AssertionError','pytest',root)
        assert p and p[0].file=='tests/test_x.py' and p[0].line==7 and p[0].column==3
