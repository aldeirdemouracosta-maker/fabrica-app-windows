"""
Fábrica no terminal (Linux, macOS e Windows), no estilo do Codex CLI.

    fabrica                         conversa na pasta atual
    fabrica "corrija os testes"     conversa já começando por esse pedido
    fabrica exec "pedido" [--auto] [--json]   uma tarefa e sai (scripts, CI)
    fabrica modelos                 lista os modelos da IA configurada

A IA local é o padrão: na primeira vez o comando procura Ollama, llama.cpp ou LM Studio.
"""

from __future__ import annotations

import argparse
import dataclasses
import os
import sys
from pathlib import Path

from fabrica import APP_NAME, APP_VERSION

EXIT_OK, EXIT_ERROR, EXIT_CONFIG, EXIT_INTERRUPTED = 0, 1, 2, 130


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    g = common.add_argument_group("IA (vale só para esta execução)")
    g.add_argument("--local", action="store_true", help="IA local (detecta Ollama, llama.cpp ou LM Studio)")
    g.add_argument("--servidor", choices=["ollama", "llama.cpp", "lmstudio"], help="servidor local específico")
    g.add_argument("--url", help="endereço do servidor local compatível com OpenAI (ex.: http://pc:8080/v1)")
    g.add_argument("--claude", action="store_true", help="Claude (API da Anthropic)")
    g.add_argument("--nuvem", choices=["gemini", "openai", "openrouter", "groq"], help="outra API na nuvem")
    g.add_argument("-m", "--modelo", help="modelo a usar")
    o = common.add_argument_group("projeto e permissões")
    o.add_argument("-C", "--pasta", default=".", help="pasta do projeto (padrão: a atual)")
    o.add_argument("--modo", choices=["leitura", "manual", "auto"], help="permissões do agente")
    o.add_argument("--auto", action="store_true", help="atalho para --modo auto (altera e roda sem perguntar)")
    o.add_argument("--sem-cor", action="store_true", help="sem cores nem animação")

    p = argparse.ArgumentParser(
        prog="fabrica", parents=[common], add_help=False,
        usage="fabrica [opções] [pedido]   |   fabrica exec <pedido> [--auto] [--json]   |   fabrica modelos",
        description=f"{APP_NAME} no terminal: uma assistente de programação que lê, altera, testa e "
                    "explica o seu projeto. IA local por padrão.",
        epilog="Na conversa, digite /ajuda para ver os comandos.")
    p._positionals.title = "argumentos"
    p._optionals.title = "opções"
    p.add_argument("-h", "--ajuda", action="help", help="mostra esta ajuda")
    p.add_argument("--versao", action="version", version=f"{APP_NAME} (terminal) {APP_VERSION}",
                   help="mostra a versão")
    p.add_argument("--json", action="store_true", help="(com exec) eventos em JSON, um por linha")
    p.add_argument("pedido", nargs="*", help="pedido inicial; 'exec <pedido>' roda e sai; 'modelos' lista modelos")
    return p


def parse(argv: list[str]):
    args = build_parser().parse_intermixed_args(argv)
    args.cmd = None
    if args.pedido and args.pedido[0] in ("exec", "modelos"):
        args.cmd, args.pedido = args.pedido[0], args.pedido[1:]
        if args.cmd == "exec" and not args.pedido:
            build_parser().error("exec precisa de um pedido, ex.: fabrica exec \"rode os testes\"")
    return args


def _load(args):
    from fabrica.core.config import SettingsStore
    from fabrica.core.secrets import SecretStore

    store = SettingsStore()
    first_run = not store.path.exists()
    settings = store.load()
    try:
        secrets = SecretStore()
    except Exception:  # keyring ausente: usa variáveis de ambiente e o arquivo protegido
        secrets = SecretStore(backend=_NoKeyring())
    return store, settings, secrets, first_run


class _NoKeyring:
    def get_password(self, *_):
        return None

    def set_password(self, *_):
        raise RuntimeError("sem cofre")

    def delete_password(self, *_):
        pass


def _apply_flags(session, args, first_run: bool):
    """As opções da linha de comando valem só para esta execução (não alteram a configuração)."""
    from fabrica.cli.session import detect_local_server, pick_model
    from fabrica.providers import local_provider

    s = session.settings
    if first_run and not (args.claude or args.nuvem):
        found = detect_local_server(timeout=3)
        s.provider = "local"
        if found:
            _, s.local_base_url, models = found
            s.local_model = pick_model(models, "")
        session.store.save(s)
    session.settings = s = dataclasses.replace(s)          # cópia: flags não são gravadas
    session.store = _ReadOnlyStore(session.store, s)
    if args.local:
        found = detect_local_server()
        s.provider = "local"
        if found:
            _, s.local_base_url, models = found
            s.local_model = args.modelo or pick_model(models, s.local_model)
    if args.servidor:
        s.provider = "local"
        s.local_base_url = local_provider.LOCAL_SERVERS[{"ollama": "Ollama", "lmstudio": "LM Studio",
                                                         "llama.cpp": "llama.cpp (llama-server)"}[args.servidor]]
    if args.url:
        s.provider, s.local_base_url = "local", args.url.rstrip("/")
    if args.claude:
        s.provider = "anthropic"
    if args.nuvem:
        service = {"gemini": "Google Gemini", "openai": "OpenAI", "openrouter": "OpenRouter", "groq": "Groq"}[args.nuvem]
        if s.cloud_service != service:
            s.cloud_model = ""
        s.provider, s.cloud_service = "cloud", service
        s.cloud_base_url = local_provider.CLOUD_PRESETS[service]
        s.cloud_model = s.cloud_model or {"Google Gemini": "gemini-2.5-flash"}.get(service, "")
    if args.modelo:
        if s.provider == "local":
            s.local_model = args.modelo
        elif s.provider == "cloud":
            s.cloud_model = args.modelo
        else:
            s.anthropic_model = args.modelo
    elif s.provider == "local" and (args.servidor or args.url):
        try:
            s.local_model = pick_model(local_provider.list_models(s.local_base_url, timeout=2), s.local_model)
        except Exception:
            pass
    if args.auto:
        s.approval_mode = "auto"
    elif args.modo:
        s.approval_mode = args.modo


class _ReadOnlyStore:
    """Grava só o que o usuário muda na conversa (/ia, /modo), não as opções da linha de comando."""

    def __init__(self, real, overridden):
        self.real = real
        self.path = real.path

    def save(self, settings):
        self.real.save(settings)

    def load(self):
        return self.real.load()


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    args = parse(argv)

    from fabrica.cli.render import Console, JsonReporter, Reporter
    from fabrica.cli.session import Session
    from fabrica.providers.base import ProviderError

    root = Path(args.pasta).expanduser().resolve()
    if not root.is_dir():
        print(f"Pasta não encontrada: {root}", file=sys.stderr)
        return EXIT_CONFIG
    json_mode = args.json and args.cmd == "exec"
    con = Console(color=False if (args.sem_cor or json_mode) else None,
                  animate=False if (args.sem_cor or json_mode) else None)
    store, settings, secrets, first_run = _load(args)
    reporter = (JsonReporter if json_mode else Reporter)(con, settings.assistant_name or "Ada")
    session = Session(root, settings, store, secrets, con, reporter)
    _apply_flags(session, args, first_run)

    if args.cmd == "modelos":
        try:
            for m in session.models():
                print(m)
            return EXIT_OK
        except Exception as e:
            print(f"Não consegui listar os modelos: {e}", file=sys.stderr)
            return EXIT_CONFIG

    if args.cmd == "exec":
        session.interactive = False
        fixed = None if args.modelo else session.autofix_local_model()
        if fixed and not json_mode:
            con.line(con.c(f"ℹ {fixed}", "cyan"))
        if session.settings.approval_mode == "manual" and not sys.stdin.isatty():
            session.settings.approval_mode = "leitura"
            con.line(con.c("Sem terminal para perguntar permissões: rodando em modo leitura "
                           "(use --auto para permitir alterações).", "yellow")) if not json_mode else None
        try:
            result = session.run_task(" ".join(args.pedido))
        except ProviderError as e:
            print(f"✖ {e}", file=sys.stderr)
            return EXIT_CONFIG
        if result.stopped:
            return EXIT_INTERRUPTED
        return EXIT_ERROR if result.error else EXIT_OK

    if args.pedido:
        session.banner()
        try:
            session.run_task(" ".join(args.pedido))
        except ProviderError as e:
            con.line(con.c(f"✖ {e}", "red"))
        session.banner = lambda: None       # já mostrado
    if not sys.stdin.isatty() and not args.pedido:
        # Entrada por pipe: cada linha é um pedido (útil em scripts simples).
        for line in sys.stdin:
            if line.strip():
                session.run_task(line.strip())
        return EXIT_OK
    return session.repl()


if __name__ == "__main__":
    sys.exit(main())
