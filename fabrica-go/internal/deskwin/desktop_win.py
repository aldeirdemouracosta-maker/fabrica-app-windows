#!/usr/bin/env python3
# Servidor MCP de desktop Windows: o "robô de tela" para programas .exe de janela.
# Fala MCP por stdio (JSON-RPC por linha), igual ao Playwright MCP, e usa o
# pywinauto (backend UIA) para abrir o programa, ler a árvore de controles,
# clicar, digitar e tirar print. Só funciona de verdade no Windows com pywinauto
# instalado; em outros sistemas as ferramentas respondem um erro claro (o
# protocolo em si continua funcionando, para testes).
import json
import os
import sys
import tempfile
import time

PROTOCOL = "2025-06-18"
_state = {"app": None, "win": None}  # Application e janela atuais do pywinauto


def _pwa():
    """Importa pywinauto sob demanda; devolve o módulo ou levanta erro claro."""
    try:
        from pywinauto import Application  # noqa: F401
        import pywinauto
        return pywinauto
    except Exception as e:  # ImportError no Linux, ou falta de dependência
        raise RuntimeError(
            "pywinauto não está disponível neste sistema (só funciona no Windows, "
            "com 'pip install pywinauto'): %s" % e
        )


def _tree(ctrl, depth=0, maxdepth=6, lines=None):
    if lines is None:
        lines = []
    if depth > maxdepth or len(lines) > 400:
        return lines
    try:
        info = ctrl.element_info
        name = (info.name or "").strip()
        ctype = info.control_type or ""
        aid = info.automation_id or ""
        tag = ctype or "?"
        label = name[:60]
        extra = (" id=%s" % aid) if aid else ""
        lines.append("%s%s: %r%s" % ("  " * depth, tag, label, extra))
        for child in ctrl.children():
            _tree(child, depth + 1, maxdepth, lines)
    except Exception:
        pass
    return lines


def _window():
    if _state["win"] is None:
        raise RuntimeError("nenhuma janela aberta: use 'abrir' primeiro (exe ou titulo).")
    return _state["win"]


# ----- ferramentas -----

def tool_abrir(args):
    pwa = _pwa()
    exe = (args.get("exe") or "").strip()
    titulo = (args.get("titulo") or "").strip()
    if exe:
        app = pwa.Application(backend="uia").start(exe)
        time.sleep(1.5)
        _state["app"] = app
        _state["win"] = app.top_window()
    elif titulo:
        app = pwa.Application(backend="uia").connect(title_re=".*%s.*" % titulo, timeout=10)
        _state["app"] = app
        _state["win"] = app.window(title_re=".*%s.*" % titulo)
    else:
        raise RuntimeError("informe 'exe' (caminho do programa) ou 'titulo' (janela já aberta).")
    _state["win"].wait("visible", timeout=10)
    return "Janela aberta. Árvore de controles:\n" + "\n".join(_tree(_state["win"]))


def tool_arvore(args):
    return "\n".join(_tree(_window()))


def tool_clicar(args):
    texto = (args.get("texto") or "").strip()
    tipo = (args.get("tipo") or "").strip()
    if not texto:
        raise RuntimeError("informe 'texto' (o rótulo do controle a clicar).")
    win = _window()
    kw = {"title_re": ".*%s.*" % texto}
    if tipo:
        kw["control_type"] = tipo
    ctrl = win.child_window(**kw)
    ctrl.click_input()
    return "Cliquei em %r." % texto


def tool_digitar(args):
    texto = args.get("texto")
    if texto is None:
        raise RuntimeError("informe 'texto' (o que digitar).")
    campo = (args.get("campo") or "").strip()
    win = _window()
    if campo:
        ctrl = win.child_window(title_re=".*%s.*" % campo, control_type="Edit")
        ctrl.set_edit_text(texto)
    else:
        win.type_keys(texto, with_spaces=True)
    return "Digitei %r." % texto


def tool_print(args):
    win = _window()
    path = os.path.join(tempfile.gettempdir(), "fabrica_desktop_%d.png" % int(time.time() * 1000))
    win.capture_as_image().save(path)
    return "Print salvo em: %s" % path


def tool_fechar(args):
    try:
        if _state["win"] is not None:
            _state["win"].close()
    finally:
        _state["app"] = None
        _state["win"] = None
    return "Janela fechada."


TOOLS = [
    {"name": "abrir", "fn": tool_abrir,
     "description": "Abre um programa de janela do Windows (.exe) ou conecta a uma janela já aberta, e devolve a árvore de controles. Use no começo.",
     "inputSchema": {"type": "object", "properties": {
         "exe": {"type": "string", "description": "caminho do programa .exe para iniciar"},
         "titulo": {"type": "string", "description": "parte do título de uma janela já aberta"}}}},
    {"name": "arvore", "fn": tool_arvore,
     "description": "Devolve a árvore de controles (tipo, texto, id) da janela atual — como o 'HTML' do programa, para escolher onde clicar.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "clicar", "fn": tool_clicar,
     "description": "Clica num controle da janela pelo texto (e tipo opcional: Button, MenuItem, etc.).",
     "inputSchema": {"type": "object", "properties": {
         "texto": {"type": "string", "description": "rótulo do controle a clicar"},
         "tipo": {"type": "string", "description": "tipo do controle (Button, MenuItem, CheckBox…), opcional"}},
         "required": ["texto"]}},
    {"name": "digitar", "fn": tool_digitar,
     "description": "Digita um texto na janela, num campo específico (por rótulo) ou onde estiver o foco.",
     "inputSchema": {"type": "object", "properties": {
         "texto": {"type": "string", "description": "o que digitar"},
         "campo": {"type": "string", "description": "rótulo do campo de texto, opcional"}},
         "required": ["texto"]}},
    {"name": "print", "fn": tool_print,
     "description": "Tira uma captura de tela da janela atual e devolve o caminho do arquivo.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "fechar", "fn": tool_fechar,
     "description": "Fecha a janela atual.",
     "inputSchema": {"type": "object", "properties": {}}},
]
_BY_NAME = {t["name"]: t for t in TOOLS}


def _send(msg):
    sys.stdout.write(json.dumps(msg) + "\n")
    sys.stdout.flush()


def _result(id_, text, is_error=False):
    _send({"jsonrpc": "2.0", "id": id_, "result": {
        "content": [{"type": "text", "text": text}], "isError": is_error}})


def handle(msg):
    method = msg.get("method")
    id_ = msg.get("id")
    if method == "initialize":
        asked = (msg.get("params") or {}).get("protocolVersion") or PROTOCOL
        _send({"jsonrpc": "2.0", "id": id_, "result": {
            "protocolVersion": asked,
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "DesktopWin", "version": "0.1.0"}}})
    elif method in ("notifications/initialized", "initialized"):
        pass  # notificação, sem resposta
    elif method == "ping":
        _send({"jsonrpc": "2.0", "id": id_, "result": {}})
    elif method == "tools/list":
        _send({"jsonrpc": "2.0", "id": id_, "result": {
            "tools": [{"name": t["name"], "description": t["description"],
                       "inputSchema": t["inputSchema"]} for t in TOOLS]}})
    elif method == "tools/call":
        params = msg.get("params") or {}
        name = params.get("name")
        args = params.get("arguments") or {}
        t = _BY_NAME.get(name)
        if not t:
            _result(id_, "ferramenta desconhecida: %s" % name, is_error=True)
            return
        try:
            _result(id_, t["fn"](args))
        except Exception as e:
            _result(id_, "ERRO: %s" % e, is_error=True)
    elif id_ is not None:
        _send({"jsonrpc": "2.0", "id": id_, "error": {"code": -32601, "message": "método não suportado: %s" % method}})


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except Exception:
            continue
        try:
            handle(msg)
        except Exception as e:
            if msg.get("id") is not None:
                _send({"jsonrpc": "2.0", "id": msg.get("id"),
                       "error": {"code": -32603, "message": str(e)}})


if __name__ == "__main__":
    main()
