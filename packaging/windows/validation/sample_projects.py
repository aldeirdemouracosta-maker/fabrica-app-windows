"""Gera projetos de exemplo genéricos (descartáveis) para o robô de QA.

Cada projeto é um dict nome -> (arquivos, stack_esperada, arquivo_alvo_da_edicao, pode_compilar_python).
Nada aqui toca em projetos reais do usuário: tudo é criado em diretório temporário.
"""
from __future__ import annotations
import io
import zipfile
from pathlib import Path

PROJECTS = {
    "py_cli_ok": ({
        "requirements.txt": "requests\n",
        "main.py": "def soma(a, b):\n    return a + b\n\nif __name__ == '__main__':\n    print(soma(1, 2))\n",
        "tests/test_main.py": "from main import soma\n\ndef test_soma():\n    assert soma(1, 2) == 3\n",
    }, "Python", "main.py", True),
    "py_syntax_error": ({
        "requirements.txt": "",
        "app.py": "def quebrado(:\n    pass\n",
    }, "Python", "app.py", False),
    "py_failing_test": ({
        "pyproject.toml": "[project]\nname='x'\nversion='0'\n",
        "lib.py": "def dobro(x):\n    return x * 3\n",
        "tests/test_lib.py": "from lib import dobro\n\ndef test_dobro():\n    assert dobro(2) == 4\n",
    }, "Python", "lib.py", True),
    "py_pyside_app": ({
        "requirements.txt": "PySide6>=6.8\n",
        "run.py": "print('gui')\n",
    }, "Python / PySide6", "run.py", True),
    "node_app": ({
        "package.json": '{"name":"n","version":"1.0.0","scripts":{"test":"echo ok"}}\n',
        "index.js": "console.log('oi');\n",
    }, "Node / JavaScript", "index.js", False),
    "node_bad_package_json": ({
        "package.json": "{ nao e json",
        "index.js": "1+1\n",
    }, "Node / JavaScript", "index.js", False),
    "rust_crate": ({
        "Cargo.toml": "[package]\nname='r'\nversion='0.1.0'\nedition='2021'\n",
        "src/main.rs": "fn main() { println!(\"oi\"); }\n",
    }, "Rust", "src/main.rs", False),
    "go_module": ({
        "go.mod": "module ex\n\ngo 1.22\n",
        "main.go": "package main\nfunc main() {}\n",
    }, "Go", "main.go", False),
    "java_maven": ({
        "pom.xml": "<project/>\n",
        "src/Main.java": "class Main { public static void main(String[] a){} }\n",
    }, "Java / JVM", "src/Main.java", False),
    "c_cmake": ({
        "CMakeLists.txt": "cmake_minimum_required(VERSION 3.10)\nproject(x C)\nadd_executable(x main.c)\n",
        "main.c": "int main(void){return 0;}\n",
    }, "C / C++", "main.c", False),
    "dotnet_app": ({
        "App.csproj": "<Project Sdk='Microsoft.NET.Sdk'/>\n",
        "Program.cs": "System.Console.WriteLine(1);\n",
    }, ".NET / C#", "Program.cs", False),
    "static_site": ({
        "index.html": "<h1>Olá</h1>\n",
        "style.css": "h1{color:red}\n",
    }, "Desconhecido", "index.html", False),
    "unicode_names": ({
        "requirements.txt": "",
        "módulo útil.py": "x = 'ação'\n",
        "pasta ç/ñ.py": "y = 1\n",
    }, "Python", "módulo útil.py", True),
    "secrets_in_source": ({
        "requirements.txt": "",
        "config.py": "API_KEY = '" + "sk-" + "abcdefghijklmnopqrstuvwxyz123456" + "'\n",
    }, "Python", "config.py", True),
    "binary_and_big": ({
        "requirements.txt": "",
        "main.py": "print(1)\n",
    }, "Python", "main.py", True),
    "empty_project": ({}, "Desconhecido", None, False),
}


def write_project(base: Path, name: str) -> Path:
    files, *_ = PROJECTS[name]
    root = base / name
    root.mkdir(parents=True, exist_ok=True)
    for rel, content in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    if name == "binary_and_big":
        (root / "blob.bin").write_bytes(bytes(range(256)) * 2000)
        (root / "grande.py").write_text("# linha\n" * 200_000, encoding="utf-8")
    return root


def make_zip(path: Path, kind: str) -> Path:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        if kind == "ok":
            zf.writestr("proj/requirements.txt", "")
            zf.writestr("proj/main.py", "print(1)\n")
        elif kind == "zip_slip":
            zf.writestr("proj/ok.py", "1\n")
            zf.writestr("../evil.py", "boom\n")
        elif kind == "absolute":
            zf.writestr("/tmp/evil_abs.py", "boom\n")
        elif kind == "bomb":
            zf.writestr("proj/zeros.bin", b"\0" * (64 * 1024 * 1024))
        else:
            raise ValueError(kind)
    path.write_bytes(buf.getvalue())
    return path
