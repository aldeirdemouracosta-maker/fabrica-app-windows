"""Ferramentas que o agente usa dentro da pasta do projeto."""

from __future__ import annotations

import ast
import difflib
import json
import os
import shutil
import re
import subprocess
import threading
import time
from pathlib import Path

import psutil

from fabrica.agent.history import ChangeSet, resolve_inside

MAX_OUTPUT = 30_000
MAX_FILE_BYTES = 2 * 1024 * 1024
COMMAND_TIMEOUT_S = 300
SKIP_DIRS = {".git", ".fabrica", ".venv", "venv", "env", "node_modules", "__pycache__",
             ".pytest_cache", ".mypy_cache", "dist", "build", "target", "bin", "obj", ".idea", ".vs"}

READ_ONLY = {"list_dir", "read_file", "search", "glob", "update_plan", "ask_user"}

# Formato neutro: cada provedor converte para o seu (Anthropic ou OpenAI).
TOOL_SPECS = [
    {
        "name": "list_dir",
        "description": "Lista arquivos e pastas do projeto. Use '.' para a raiz. "
                       "Pastas pesadas (.git, node_modules, .venv, dist...) são omitidas.",
        "schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Caminho relativo ao projeto."},
                "recursive": {"type": "boolean", "description": "Incluir subpastas (até 4 níveis)."},
            },
            "required": ["path"],
        },
    },
    {
        "name": "read_file",
        "description": "Lê um arquivo de texto do projeto. Devolve o conteúdo com números de linha.",
        "schema": {
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
    },
    {
        "name": "search",
        "description": "Procura uma expressão regular (sintaxe Python) em todos os arquivos de texto "
                       "do projeto. Devolve arquivo:linha: trecho.",
        "schema": {
            "type": "object",
            "properties": {"pattern": {"type": "string"}},
            "required": ["pattern"],
        },
    },
    {
        "name": "glob",
        "description": "Acha arquivos pelo nome com um padrão glob, por exemplo '**/*.py' ou 'src/**/teste_*'. "
                       "Devolve os caminhos relativos ao projeto.",
        "schema": {
            "type": "object",
            "properties": {"pattern": {"type": "string"}},
            "required": ["pattern"],
        },
    },
    {
        "name": "write_file",
        "description": "Cria um arquivo novo ou substitui um arquivo inteiro. "
                       "Para mudar só um trecho de um arquivo existente, use edit_file.",
        "large_input": True,
        "schema": {
            "type": "object",
            "properties": {"path": {"type": "string"}, "content": {"type": "string"}},
            "required": ["path", "content"],
        },
    },
    {
        "name": "edit_file",
        "description": "Troca um trecho exato de um arquivo existente. old_text precisa aparecer "
                       "exatamente uma vez no arquivo (sem os números de linha do read_file).",
        "large_input": True,
        "schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "old_text": {"type": "string"},
                "new_text": {"type": "string"},
            },
            "required": ["path", "old_text", "new_text"],
        },
    },
    {
        "name": "update_plan",
        "description": "Mostra ao usuário o plano da tarefa como checklist. Use no início de tarefas com "
                       "mais de um passo e atualize os status conforme avança.",
        "schema": {
            "type": "object",
            "properties": {
                "steps": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "text": {"type": "string"},
                            "status": {"type": "string", "enum": ["pendente", "em_andamento", "concluido"]},
                        },
                        "required": ["text", "status"],
                    },
                },
            },
            "required": ["steps"],
        },
    },
    {
        "name": "ask_user",
        "description": "Faz uma pergunta ao usuário e espera a resposta. Use só quando faltar uma decisão que "
                       "só ele pode tomar (ex.: qual biblioteca usar, se pode apagar algo). Dê opções curtas "
                       "quando houver.",
        "schema": {
            "type": "object",
            "properties": {
                "question": {"type": "string"},
                "options": {"type": "array", "items": {"type": "string"},
                            "description": "Respostas sugeridas (opcional)."},
            },
            "required": ["question"],
        },
    },
    {
        "name": "run_command",
        "description": "Executa um comando na pasta do projeto (PowerShell no Windows, bash no Linux), por exemplo "
                       "'python -m pytest -q', 'npm test', 'git status'. Limite de 5 minutos, sem "
                       "entrada interativa. Devolve a saída e o código de término.",
        "schema": {
            "type": "object",
            "properties": {"command": {"type": "string"}},
            "required": ["command"],
        },
    },
]
_SPEC_BY_NAME = {s["name"]: s for s in TOOL_SPECS}


# Nomes que modelos pequenos costumam usar (vindos de outros agentes) -> nossa ferramenta.
TOOL_ALIASES = {
    "ls": "list_dir", "list": "list_dir", "list_files": "list_dir", "list_directory": "list_dir",
    "read": "read_file", "cat": "read_file", "open_file": "read_file", "view": "read_file",
    "grep": "search", "search_files": "search", "find_in_files": "search",
    "find": "glob", "find_files": "glob", "file_search": "glob",
    "write": "write_file", "create_file": "write_file", "save_file": "write_file",
    "edit": "edit_file", "replace": "edit_file", "str_replace": "edit_file", "patch_file": "edit_file",
    "bash": "run_command", "shell": "run_command", "run": "run_command", "exec": "run_command",
    "execute": "run_command", "execute_command": "run_command", "terminal": "run_command",
    "todo_write": "update_plan", "plan": "update_plan", "set_plan": "update_plan",
    "ask": "ask_user", "ask_question": "ask_user", "question": "ask_user", "ask_followup_question": "ask_user",
}
# Nomes de campo alternativos -> nosso nome.
ARG_ALIASES = {
    "path": ("file_path", "filepath", "file", "filename", "dir", "directory", "folder"),
    "content": ("contents", "text", "code", "data", "file_text"),
    "old_text": ("old", "old_string", "old_str", "search", "find", "original"),
    "new_text": ("new", "new_string", "new_str", "replace", "replacement", "updated"),
    "command": ("cmd", "bash", "shell", "script"),
    "pattern": ("query", "regex", "glob", "expression", "term"),
    "steps": ("plan", "todos", "items", "tasks"),
    "question": ("prompt", "message", "text", "q"),
    "options": ("choices", "answers", "suggestions"),
}


def tool_name(name) -> str | None:
    """Nome da ferramenta tolerante a variações ('bash', 'Read_File', 'read_fle')."""
    if not isinstance(name, str):
        return None
    key = name.strip().lower().replace("-", "_").replace(" ", "_")
    key = key.rsplit(".", 1)[-1]  # "functions.read_file"
    if key in _SPEC_BY_NAME:
        return key
    if key in TOOL_ALIASES:
        return TOOL_ALIASES[key]
    close = difflib.get_close_matches(key, list(_SPEC_BY_NAME), n=1, cutoff=0.8)
    return close[0] if close else None


def repair_json(text):
    """Tenta ler o JSON quase certo que modelos pequenos mandam (vírgula sobrando, aspas simples...)."""
    if not isinstance(text, str):
        return None
    body = text.strip()
    fence = re.search(r"```(?:json)?\s*(.+?)```", body, re.S)
    if fence:
        body = fence.group(1).strip()
    if not body:
        return {}
    candidates = [body]
    fixed = re.sub(r",\s*([}\]])", r"\1", body)
    candidates.append(fixed)
    opened = fixed.count("{") - fixed.count("}")
    if 0 < opened <= 3:
        candidates.append(fixed + "}" * opened)
    for c in candidates:
        try:
            return json.loads(c)
        except ValueError:
            pass
    for c in candidates:  # estilo Python: aspas simples, True/False/None
        try:
            value = ast.literal_eval(c)
        except (ValueError, SyntaxError, MemoryError, RecursionError):
            continue
        if isinstance(value, (dict, list)):
            return value
    return None


def normalize_call(name, args):
    """Corrige o nome da ferramenta e os nomes dos campos; devolve (nome, argumentos)."""
    real = tool_name(name) or name
    if isinstance(args, str):
        repaired = repair_json(args)
        args = repaired if repaired is not None else args
    spec = _SPEC_BY_NAME.get(real)
    if spec is None or not isinstance(args, dict):
        return real, args
    props = spec["schema"]["properties"]
    out = dict(args)
    for key in props:
        if key in out:
            continue
        for alias in ARG_ALIASES.get(key, ()):
            if alias in out and alias not in props:
                out[key] = out.pop(alias)
                break
    if real == "update_plan" and isinstance(out.get("steps"), list):
        # Aceita uma lista de textos simples.
        out["steps"] = [s if isinstance(s, dict) else {"text": str(s), "status": "pendente"} for s in out["steps"]]
    return real, out


class ToolError(RuntimeError):
    pass


class Cancelled(Exception):
    pass


def validate(name: str, args) -> str | None:
    """Confere os campos obrigatórios (a IA pode mandar entrada incompleta)."""
    spec = _SPEC_BY_NAME.get(name)
    if spec is None:
        return f"Ferramenta desconhecida: {name}"
    if not isinstance(args, dict):
        return "Entrada inválida: esperado um objeto."
    types = {"string": str, "array": list, "boolean": bool, "object": dict}
    props = spec["schema"]["properties"]
    for key in spec["schema"]["required"]:
        expected = types.get(props[key]["type"], object)
        if not isinstance(args.get(key), expected):
            return f"Campo obrigatório ausente ou inválido: {key}"
    if name == "update_plan":
        for step in args["steps"]:
            if not isinstance(step, dict) or not isinstance(step.get("text"), str):
                return "Cada passo do plano precisa de 'text' e 'status'."
    return None


def truncate(text: str, limit: int = MAX_OUTPUT) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n... [saída cortada: {len(text) - limit} caracteres omitidos]"


class ToolBox:
    def __init__(self, project_root: Path):
        self.root = Path(project_root).resolve()
        self._cancel = threading.Event()
        self._proc: subprocess.Popen | None = None

    def cancel(self):
        self._cancel.set()
        if self._proc is not None:
            _kill_tree(self._proc.pid)

    def reset(self):
        self._cancel.clear()

    def execute(self, changes: ChangeSet, name: str, args: dict) -> str:
        if name == "list_dir":
            return self.list_dir(args["path"], bool(args.get("recursive")))
        if name == "read_file":
            return self.read_file(args["path"])
        if name == "search":
            return self.search(args["pattern"])
        if name == "glob":
            return self.glob(args["pattern"])
        if name == "write_file":
            changes.write(args["path"], args["content"])
            return f"Arquivo salvo: {args['path']} ({len(args['content'])} caracteres)."
        if name == "edit_file":
            return self.edit_file(changes, args["path"], args["old_text"], args["new_text"])
        if name == "run_command":
            return self.run_command(args["command"])
        if name in ("update_plan", "ask_user"):
            raise ToolError(f"{name} é tratado pelo agente.")
        raise ToolError(f"Ferramenta desconhecida: {name}")

    # ---------------------------------------------------------------- leitura

    def _existing(self, rel: str) -> Path:
        path = resolve_inside(self.root, rel)
        if not path.exists():
            raise ToolError(f"Não encontrado: {rel}")
        return path

    def list_dir(self, rel: str, recursive: bool = False) -> str:
        start = self._existing(rel or ".")
        if not start.is_dir():
            raise ToolError(f"{rel} não é uma pasta.")
        lines: list[str] = []

        def walk(folder: Path, depth: int):
            try:
                entries = sorted(folder.iterdir(), key=lambda p: (p.is_file(), p.name.lower()))
            except OSError:
                return
            for entry in entries:
                if entry.name in SKIP_DIRS or len(lines) >= 1500:
                    continue
                shown = entry.relative_to(self.root).as_posix()
                lines.append(shown + "/" if entry.is_dir() else shown)
                if recursive and entry.is_dir() and depth < 4:
                    walk(entry, depth + 1)

        walk(start, 1)
        return "\n".join(lines) or "(pasta vazia)"

    def read_file(self, rel: str) -> str:
        path = self._existing(rel)
        if path.is_dir():
            raise ToolError(f"{rel} é uma pasta; use list_dir.")
        if path.stat().st_size > MAX_FILE_BYTES:
            raise ToolError("Arquivo maior que 2 MiB.")
        raw = path.read_bytes()
        if b"\x00" in raw[:8192]:
            raise ToolError("Arquivo binário; não pode ser lido como texto.")
        text = raw.decode("utf-8", errors="replace")
        if not text:
            return "(arquivo vazio)"
        return "\n".join(f"{i:>5}  {line}" for i, line in enumerate(text.splitlines(), 1))

    def search(self, pattern: str) -> str:
        try:
            rx = re.compile(pattern)
        except re.error as e:
            raise ToolError(f"Expressão regular inválida: {e}") from e
        hits: list[str] = []
        for dirpath, dirnames, filenames in os.walk(self.root):
            dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
            for fname in sorted(filenames):
                path = Path(dirpath) / fname
                try:
                    if path.stat().st_size > MAX_FILE_BYTES:
                        continue
                    text = path.read_text(encoding="utf-8")
                except (OSError, UnicodeDecodeError):
                    continue
                rel = path.relative_to(self.root).as_posix()
                for i, line in enumerate(text.splitlines(), 1):
                    if rx.search(line):
                        hits.append(f"{rel}:{i}: {line.strip()[:200]}")
                        if len(hits) >= 300:
                            return "\n".join(hits) + "\n(limitado a 300 resultados)"
        return "\n".join(hits) or "Nenhuma ocorrência."

    def glob(self, pattern: str) -> str:
        pattern = pattern.strip().lstrip("./") or "*"
        # "*.py" sem pasta procura em todo o projeto, como no Claude Code e no Codex.
        patterns = [pattern] if "/" in pattern else [pattern, "**/" + pattern]
        hits: list[str] = []
        for dirpath, dirnames, filenames in os.walk(self.root):
            dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
            for fname in sorted(filenames):
                rel = (Path(dirpath) / fname).relative_to(self.root).as_posix()
                if any(_glob_match(rel, p) for p in patterns):
                    hits.append(rel)
                    if len(hits) >= 500:
                        return "\n".join(hits) + "\n(limitado a 500 arquivos)"
        return "\n".join(hits) or "Nenhum arquivo encontrado."

    # ---------------------------------------------------------------- escrita

    def edit_file(self, changes: ChangeSet, rel: str, old: str, new: str) -> str:
        path = self._existing(rel)
        with open(path, encoding="utf-8", newline="") as fh:  # preserva \r\n do Windows
            current = fh.read()
        # Tolera finais de linha do Windows no arquivo e \n vindo da IA.
        if old not in current and "\r\n" in current and "\r\n" not in old:
            old, new = old.replace("\n", "\r\n"), new.replace("\n", "\r\n")
        count = current.count(old) if old else 0
        if count == 0:
            raise ToolError("old_text não encontrado. Leia o arquivo de novo e copie o trecho exato.")
        if count > 1:
            raise ToolError(f"old_text aparece {count} vezes; inclua linhas vizinhas para torná-lo único.")
        changes.write(rel, current.replace(old, new, 1))
        return f"Arquivo editado: {rel}"

    # --------------------------------------------------------------- comandos

    def run_command(self, command: str, timeout_s: int = COMMAND_TIMEOUT_S) -> str:
        if self._cancel.is_set():
            raise Cancelled()
        if os.name == "nt":
            argv = ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                    "-Command", powershell_command(command)]
            extra = {"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP}
        else:
            argv = [shutil.which("bash") or "sh", "-c", command]
            extra = {"start_new_session": True}
        env = dict(os.environ)
        # PYTHONDONTWRITEBYTECODE: sem .pyc, uma edição feita no mesmo segundo do último teste (e com o
        # mesmo tamanho) não faz o Python rodar a versão antiga do arquivo.
        env.update({"PYTHONUNBUFFERED": "1", "CI": "1", "GIT_TERMINAL_PROMPT": "0",
                    "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"})
        env.pop("ANTHROPIC_API_KEY", None)  # a chave do app não vaza para o projeto

        proc = subprocess.Popen(
            argv, cwd=self.root, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, env=env, **extra,
        )
        self._proc = proc
        chunks: list[bytes] = []
        reader = threading.Thread(target=lambda: chunks.extend(iter(lambda: proc.stdout.read(4096), b"")),
                                  daemon=True)
        reader.start()
        deadline = time.monotonic() + timeout_s
        timed_out = False
        try:
            while proc.poll() is None:
                if self._cancel.is_set():
                    _kill_tree(proc.pid)
                    raise Cancelled()
                if time.monotonic() > deadline:
                    timed_out = True
                    _kill_tree(proc.pid)
                    break
                time.sleep(0.05)
            proc.wait(timeout=10)
            reader.join(timeout=5)
            code = proc.returncode
        finally:
            self._proc = None
        output = _decode(b"".join(chunks)).strip()
        if len(output) > MAX_OUTPUT:
            # Para comandos, o final (onde ficam os erros) é o mais importante.
            output = f"[início omitido: {len(output) - MAX_OUTPUT} caracteres]\n" + output[-MAX_OUTPUT:]
        suffix = " — interrompido: tempo limite de 5 minutos" if timed_out else ""
        return f"{output}\n[código de saída: {code}{suffix}]"


def _glob_match(rel: str, pattern: str) -> bool:
    """Padrão glob (* ? e **) contra um caminho relativo; ** vale zero ou mais pastas."""
    rx = ""
    i = 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            rx += "(?:.*/)?"
            i += 3
        elif pattern.startswith("**", i):
            rx += ".*"
            i += 2
        else:
            ch = pattern[i]
            rx += "[^/]*" if ch == "*" else "[^/]" if ch == "?" else re.escape(ch)
            i += 1
    return re.fullmatch(rx, rel) is not None


def powershell_command(command: str) -> str:
    """Ajusta o comando para o PowerShell: saída em UTF-8 e executáveis entre aspas."""
    stripped = command.lstrip()
    # No PowerShell, '"C:\\...\\python.exe" -m pytest' é erro de sintaxe; precisa de '&' na frente.
    if stripped[:1] in ('"', "'"):
        command = "& " + stripped
    # Com -Command o PowerShell sairia com 1 em qualquer falha; repassa o código real do programa.
    return (
        "[Console]::OutputEncoding = [Text.Encoding]::UTF8; $OutputEncoding = [Text.Encoding]::UTF8\n"
        + command
        + "\n$__ok = $?; if (-not $__ok) { if ($LASTEXITCODE) { exit $LASTEXITCODE } else { exit 1 } }"
    )


def _decode(data: bytes) -> str:
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("cp1252" if os.name == "nt" else "latin-1", errors="replace")


def _kill_tree(pid: int):
    try:
        parent = psutil.Process(pid)
        procs = parent.children(recursive=True) + [parent]
    except psutil.Error:
        return
    for p in procs:
        try:
            p.kill()
        except psutil.Error:
            pass
    psutil.wait_procs(procs, timeout=3)
