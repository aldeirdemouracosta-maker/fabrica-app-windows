#!/usr/bin/env python3
# Servidor MCP de desktop Linux: o "robô de tela" para programas de janela do
# Linux (GTK/Qt via acessibilidade AT-SPI). Fala MCP por stdio (JSON-RPC por
# linha), igual ao robô do Windows, e usa o dogtail para abrir o programa, ler
# a árvore de controles, clicar, digitar e tirar print. Só opera de verdade no
# Linux com dogtail + AT-SPI; em outros lugares as ferramentas respondem um erro
# claro (o protocolo em si continua funcionando, para testes).
#
# Dica de ambiente (uma vez por sessão gráfica):
#   gsettings set org.gnome.desktop.interface toolkit-accessibility true
# Apps Qt podem precisar de QT_ACCESSIBILITY=1.
import json
import os
import sys
import tempfile
import time

PROTOCOL = "2025-06-18"
_state = {"app": None, "name": None}


def _dt():
    """Importa dogtail sob demanda; devolve (tree_root, utils) ou erro claro."""
    try:
        from dogtail.tree import root  # noqa: F401
        from dogtail import utils
        return root, utils
    except Exception as e:
        raise RuntimeError(
            "dogtail/AT-SPI não está disponível neste sistema (só no Linux, com "
            "'pip install dogtail' e acessibilidade ligada: "
            "gsettings set org.gnome.desktop.interface toolkit-accessibility true): %s" % e
        )


def _tree(node, depth=0, maxdepth=6, lines=None):
    if lines is None:
        lines = []
    if depth > maxdepth or len(lines) > 400:
        return lines
    try:
        name = (getattr(node, "name", "") or "").strip()
        role = getattr(node, "roleName", "") or "?"
        lines.append("%s%s: %r" % ("  " * depth, role, name[:60]))
        for child in getattr(node, "children", []):
            _tree(child, depth + 1, maxdepth, lines)
    except Exception:
        pass
    return lines


def _app():
    if _state["app"] is None:
        raise RuntimeError("nenhum programa aberto: use 'abrir' primeiro (app ou nome).")
    return _state["app"]


# ----- ferramentas -----

def tool_abrir(args):
    root, utils = _dt()
    app_cmd = (args.get("app") or "").strip()
    nome = (args.get("nome") or "").strip()
    if app_cmd:
        utils.run(app_cmd)
        time.sleep(2.0)
        alvo = nome or os.path.basename(app_cmd.split()[0])
        _state["app"] = root.application(alvo)
        _state["name"] = alvo
    elif nome:
        _state["app"] = root.application(nome)
        _state["name"] = nome
    else:
        raise RuntimeError("informe 'app' (comando para abrir) ou 'nome' (programa já aberto).")
    return "Programa aberto. Árvore de controles:\n" + "\n".join(_tree(_state["app"]))


def tool_arvore(args):
    return "\n".join(_tree(_app()))


def tool_clicar(args):
    texto = (args.get("texto") or "").strip()
    papel = (args.get("papel") or "").strip()
    if not texto:
        raise RuntimeError("informe 'texto' (o rótulo do controle a clicar).")
    kw = {"name": texto}
    if papel:
        kw["roleName"] = papel
    node = _app().child(**kw)
    node.click()
    return "Cliquei em %r." % texto


def tool_digitar(args):
    texto = args.get("texto")
    if texto is None:
        raise RuntimeError("informe 'texto' (o que digitar).")
    campo = (args.get("campo") or "").strip()
    if campo:
        node = _app().child(name=campo, roleName="text")
        node.text = texto
    else:
        _app().typeText(texto)
    return "Digitei %r." % texto


def tool_print(args):
    _, utils = _dt()
    path = os.path.join(tempfile.gettempdir(), "fabrica_desktop_%d.png" % int(time.time() * 1000))
    utils.screenshot(path, timeStamp=False)
    return "Print salvo em: %s" % path


def tool_fechar(args):
    try:
        if _state["app"] is not None:
            _state["app"].keyCombo("<Alt>F4")
    except Exception:
        pass
    _state["app"] = None
    _state["name"] = None
    return "Programa fechado."


TOOLS = [
    {"name": "abrir", "fn": tool_abrir,
     "description": "Abre um programa de janela do Linux (comando, ex.: gedit) ou conecta a um já aberto (nome), e devolve a árvore de controles. Use no começo.",
     "inputSchema": {"type": "object", "properties": {
         "app": {"type": "string", "description": "comando para iniciar o programa (ex.: gedit)"},
         "nome": {"type": "string", "description": "nome do programa já aberto na acessibilidade"}}}},
    {"name": "arvore", "fn": tool_arvore,
     "description": "Devolve a árvore de controles (papel, texto) do programa atual — como o 'HTML' da janela, para escolher onde clicar.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "clicar", "fn": tool_clicar,
     "description": "Clica num controle pelo texto (e papel opcional: 'push button', 'menu item', 'check box'…).",
     "inputSchema": {"type": "object", "properties": {
         "texto": {"type": "string", "description": "rótulo do controle a clicar"},
         "papel": {"type": "string", "description": "papel AT-SPI do controle (push button, menu item…), opcional"}},
         "required": ["texto"]}},
    {"name": "digitar", "fn": tool_digitar,
     "description": "Digita um texto no programa, num campo específico (por rótulo) ou onde estiver o foco.",
     "inputSchema": {"type": "object", "properties": {
         "texto": {"type": "string", "description": "o que digitar"},
         "campo": {"type": "string", "description": "rótulo do campo de texto, opcional"}},
         "required": ["texto"]}},
    {"name": "print", "fn": tool_print,
     "description": "Tira uma captura de tela e devolve o caminho do arquivo.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "fechar", "fn": tool_fechar,
     "description": "Fecha o programa atual (Alt+F4).",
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
            "serverInfo": {"name": "DesktopLinux", "version": "0.1.0"}}})
    elif method in ("notifications/initialized", "initialized"):
        pass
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
