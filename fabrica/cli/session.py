"""
Sessão de terminal: conversa com a assistente, roda cada tarefa numa thread (Ctrl+C interrompe),
pergunta permissões no próprio terminal e entende os comandos com "/".
"""

from __future__ import annotations

import html
import os
import queue
import threading
import time
from pathlib import Path

from fabrica import APP_NAME, APP_VERSION
from fabrica.agent.agent import READ_ONLY_REASON, Agent, Callbacks, RunResult, system_prompt
from fabrica.agent.factory import make_provider
from fabrica.agent.history import History, HistoryError, resolve_inside
from fabrica.agent.mentions import expand_mentions
from fabrica.agent.tools import ToolBox
from fabrica.cli.render import Console, JsonReporter, Reporter, box, colored_diff, diff_stats, fmt_int
from fabrica.core import checks as checks_mod
from fabrica.core import gitops
from fabrica.core.appstate import next_steps
from fabrica.core.config import AUTO_COMPACT_AT, APPROVAL_MODES, Settings, SettingsStore, context_limit, data_dir
from fabrica.core.secrets import ANTHROPIC_KEY, SecretStore, cloud_key_name
from fabrica.core.state import ProjectState, load_state, resume_prompt, save_state
from fabrica.core.usage import UsageLedger
from fabrica.core.workspace import inspect_project
from fabrica.providers import local_provider
from fabrica.providers.anthropic_provider import MODELS as CLAUDE_MODELS
from fabrica.providers.base import ProviderError
from fabrica.agent.describe import approval_detail, describe_action

LOCAL_ALIASES = {"ollama": "Ollama", "lmstudio": "LM Studio", "lm-studio": "LM Studio",
                 "llama.cpp": "llama.cpp (llama-server)", "llamacpp": "llama.cpp (llama-server)",
                 "llama": "llama.cpp (llama-server)"}
CLOUD_ALIASES = {"gemini": "Google Gemini", "openai": "OpenAI", "openrouter": "OpenRouter", "groq": "Groq"}
MODE_NAMES = {"leitura": "Somente leitura", "manual": "Perguntar antes", "auto": "Automático"}
HELP = """\
Escreva o que quer em português e pressione Enter (termine a linha com \\ para continuar na próxima).

  /ia                    mostra a IA em uso e se está online
  /ia local [modelo]     IA local (detecta Ollama, llama.cpp ou LM Studio)
  /ia ollama|llama.cpp|lmstudio [modelo]
  /ia claude [modelo]    /ia gemini|openai|openrouter|groq [modelo]   (API na nuvem)
  /modelos               lista os modelos da IA atual
  /chave                 guarda a chave da API da nuvem em uso
  /modo leitura|manual|auto   permissões (manual = pergunta antes de alterar ou rodar)
  /diff [id]             o que a última tarefa mudou      /desfazer [id]   desfaz a tarefa
  /historico             tarefas registradas               /testes          roda os testes do projeto
  /status                projeto, Git, IA e gasto          /commit [msg]    commit no Git
  /retomar               continua a conversa salva         /nova            começa conversa nova
  /plano <pedido>        a IA só investiga e mostra o plano; você aprova antes de ela mudar algo
  /compactar             resume a conversa para liberar contexto (automático quando enche)
  /contexto [tokens]     quanto do contexto da IA já foi usado (e muda o tamanho)
  @arquivo               no pedido, anexa o arquivo (ex.: "explique @src/main.py"); Tab completa
  !comando               roda um comando no shell, na pasta do projeto
  /sair                  sai (Ctrl+D também)"""


COMMANDS = ["/ia", "/modelos", "/chave", "/modo", "/diff", "/desfazer", "/historico", "/testes", "/status",
            "/commit", "/retomar", "/nova", "/compactar", "/contexto", "/plano", "/salvar", "/ajuda", "/sair"]
COMMAND_ARGS = {"/ia": ["local", "ollama", "llama.cpp", "lmstudio", "claude", "gemini", "openai", "openrouter", "groq"],
                "/modo": ["leitura", "manual", "auto"]}
def detect_local_server(timeout: float = 1.0) -> tuple[str, str, list[str]] | None:
    """Procura um servidor de IA local rodando nas portas padrão."""
    for name, url in local_provider.LOCAL_SERVERS.items():
        try:
            return name, url, local_provider.list_models(url, timeout=timeout)
        except Exception:
            continue
    return None


def pick_model(models: list[str], current: str = "") -> str:
    """Prefere o modelo configurado; senão um modelo de código; senão o primeiro."""
    if current and current in models:
        return current
    if current and any(m.split(":")[0] == current.split(":")[0] for m in models):
        return next(m for m in models if m.split(":")[0] == current.split(":")[0])
    coder = [m for m in models if "coder" in m.lower() or "code" in m.lower()]
    return (coder or models or [""])[0]


PLAN_REQUEST = ("MODO PLANO: investigue o projeto só com ferramentas de leitura e apresente um plano numerado "
                "e curto para o pedido abaixo (arquivos que vai mudar, comandos que vai rodar, riscos). Não altere "
                "nada e não rode comandos agora: o usuário vai aprovar o plano antes.\n\nPedido: ")
PLAN_BLOCKED = ("Bloqueado: estamos no modo plano. Ainda não altere arquivos nem rode comandos; termine de "
                "investigar e apresente o plano para o usuário aprovar.")
PLAN_GO = "Plano aprovado. Execute o plano agora, passo a passo, e rode os testes no final."


class Session:
    def __init__(self, root: Path, settings: Settings, store: SettingsStore, secrets: SecretStore,
                 console: Console, reporter: Reporter | None = None, input_fn=input):
        self.root = Path(root).resolve()
        self.settings = settings
        self.store = store
        self.secrets = secrets
        self.con = console
        self.rep = reporter or Reporter(console, settings.assistant_name or "Ada")
        self.input = input_fn
        self.interactive = True       # False em "fabrica exec": não oferece "digite o número"
        self.ledger = UsageLedger()
        self.agent: Agent | None = None
        self._resume_messages: list | None = None
        self._resume_context: str | None = None
        self._approve_all = False
        self._requests: queue.Queue = queue.Queue()
        self._answers: queue.Queue = queue.Queue()
        self.last_change: str | None = None
        self.plan: list = []
        self.next_steps: list[str] = []
        self.context_used = 0         # tokens da conversa na última volta da IA

    # ------------------------------------------------------------------ IA
    def provider_label(self) -> str:
        s = self.settings
        if s.provider == "local":
            return f"{local_provider.local_server_name(s.local_base_url)} • {s.local_model or '(sem modelo)'} (local)"
        if s.provider == "cloud":
            return f"{s.cloud_service} • {s.cloud_model or '(sem modelo)'} (nuvem)"
        return f"Claude • {s.anthropic_model} (nuvem)"

    def ai_online(self) -> tuple[bool, str]:
        s = self.settings
        if s.provider == "local":
            try:
                models = local_provider.list_models(s.local_base_url, timeout=1.5)
            except Exception:
                server = local_provider.local_server_name(s.local_base_url)
                hint = {"Ollama": "inicie com: ollama serve",
                        "llama.cpp": "inicie com: llama-server -m modelo.gguf --jinja --port 8080",
                        "LM Studio": "abra o LM Studio e ligue o servidor local"}.get(server, "")
                return False, f"servidor local não respondeu em {s.local_base_url}" + (f" — {hint}" if hint else "")
            if s.local_model and s.local_model not in models:
                return False, f"modelo '{s.local_model}' não está no servidor (veja /modelos)"
            return True, ""
        if s.provider == "cloud":
            ok = bool(self.secrets.get(cloud_key_name(s.cloud_service)))
            return ok, "" if ok else "sem chave — use /chave"
        ok = bool(self.secrets.get(ANTHROPIC_KEY))
        return ok, "" if ok else "sem chave — use /chave ou export ANTHROPIC_API_KEY=..."

    def set_ai(self, kind: str, model: str = "") -> str:
        """kind: local | ollama | llama.cpp | lmstudio | claude | gemini | openai | openrouter | groq."""
        s = self.settings
        kind = kind.lower()
        if kind == "local":
            found = detect_local_server()
            if not found:
                raise ProviderError("Nenhum servidor de IA local respondeu (Ollama 11434, llama.cpp 8080, "
                                    "LM Studio 1234). Inicie um deles e tente de novo.")
            name, url, models = found
            s.provider, s.local_base_url = "local", url
            s.local_model = model or pick_model(models, s.local_model)
        elif kind in LOCAL_ALIASES:
            s.provider, s.local_base_url = "local", local_provider.LOCAL_SERVERS[LOCAL_ALIASES[kind]]
            if model:
                s.local_model = model
            else:
                try:
                    s.local_model = pick_model(local_provider.list_models(s.local_base_url, timeout=2), s.local_model)
                except Exception:
                    pass
        elif kind in ("claude", "anthropic"):
            s.provider = "anthropic"
            s.anthropic_model = model or s.anthropic_model
        elif kind in CLOUD_ALIASES:
            service = CLOUD_ALIASES[kind]
            if s.cloud_service != service:
                s.cloud_model = ""
            s.provider, s.cloud_service = "cloud", service
            s.cloud_base_url = local_provider.CLOUD_PRESETS[service]
            s.cloud_model = model or s.cloud_model or {"Google Gemini": "gemini-2.5-flash"}.get(service, "")
        else:
            raise ProviderError(f"IA desconhecida: {kind}. Use /ajuda para ver as opções.")
        self.store.save(s)
        self._drop_agent_keep_context()
        return self.provider_label()

    def models(self) -> list[str]:
        s = self.settings
        if s.provider == "local":
            return local_provider.list_models(s.local_base_url, timeout=5)
        if s.provider == "cloud":
            return local_provider.list_models(s.cloud_base_url, timeout=10,
                                              api_key=self.secrets.get(cloud_key_name(s.cloud_service)))
        return [m for m, _ in CLAUDE_MODELS]

    def _drop_agent_keep_context(self):
        """Ao trocar de IA, a conversa segue como resumo (cada IA tem seu próprio formato)."""
        if self.agent is not None:
            msgs = self.agent.provider.export_messages()
            if msgs:
                self._resume_context = resume_prompt(ProjectState(messages=msgs, plan=self.plan))
        self.agent = None
        self._resume_messages = None

    def _make_agent(self) -> Agent:
        s = self.settings
        prompt = system_prompt(self.root, s.assistant_name, confirm_first=False)
        agent = Agent(make_provider(s, self.secrets, prompt), self.root, redact_secrets=s.redact_secrets,
                      ledger=self.ledger, daily_budget_usd=s.daily_budget_usd)
        if self._resume_messages:
            agent.provider.import_messages(self._resume_messages)
            self._resume_messages = None
        return agent

    # ------------------------------------------------------------------ tarefas
    def run_task(self, text: str, plan_only: bool = False) -> RunResult:
        shown = text
        if self.agent is not None and self.context_used >= AUTO_COMPACT_AT * self.context_limit():
            self.rep.on_info(f"O contexto da IA está quase cheio ({self.context_percent()}%); "
                               "resumindo a conversa antes de seguir.")
            self.compact()
        text, attached = expand_mentions(self.root, text)
        if plan_only:
            text = PLAN_REQUEST + text
        if attached:
            self.rep.on_info("Anexado: " + ", ".join(attached))
        if self.agent is None:
            self.agent = self._make_agent()
            if self._resume_context:
                text = f"{self._resume_context}\n\nPedido atual:\n{text}"
                self._resume_context = None
        agent = self.agent
        mode = self.settings.approval_mode
        agent.read_only = mode == "leitura" or plan_only
        agent.read_only_reason = PLAN_BLOCKED if plan_only and mode != "leitura" else READ_ONLY_REASON
        self._approve_all = mode == "auto"
        while not self._answers.empty():
            self._answers.get_nowait()
        rep = self.rep
        agent.cb = Callbacks(
            on_text=rep.on_text,
            on_tool=lambda name, args: rep.on_tool(name, describe_action(name, args), args),
            on_tool_result=rep.on_tool_result,
            on_notice=rep.on_notice,
            on_plan=self._plan,
            approve=self._approve_from_worker,
            ask=self._ask_from_worker,
        )
        rep.task_start(shown)
        box: list[RunResult] = []
        worker = threading.Thread(target=lambda: box.append(agent.run(text)), daemon=True)
        worker.start()
        interrupted = False
        while worker.is_alive():
            try:
                name, args = self._requests.get(timeout=0.1)
                if name == "ask_user":
                    self._answers.put(self._answer_question(*args))
                else:
                    self._answers.put(self._ask_approval(name, args))
            except queue.Empty:
                pass
            except (KeyboardInterrupt, EOFError):
                if not interrupted:
                    interrupted = True
                    self.con.status(None)
                    self.con.line(self.con.c("■ Interrompendo…", "yellow"))
                    agent.stop()
                self._answers.put(False)
        worker.join()
        result = box[0]
        if result.last_input_tokens:
            self.context_used = result.last_input_tokens
        stats = None
        if result.change_id:
            self.last_change = result.change_id
            try:
                stats = diff_stats(History(self.root).diff(result.change_id))
            except HistoryError:
                stats = None
        self.next_steps = next_steps(result.final_text) if not result.error else []
        rep.task_end(result, stats)
        if self.next_steps and self.interactive and not isinstance(rep, JsonReporter):
            self.con.line(self.con.c("Próximos passos: ", "bold") + "  ".join(
                f"{self.con.c(f'[{i}]', 'cyan')} {s}" for i, s in enumerate(self.next_steps, 1))
                + self.con.c("   (digite o número)", "gray"))
        self.save()
        return result

    def _plan(self, steps):
        self.plan = list(steps)
        self.rep.on_plan(steps)

    def _approve_from_worker(self, name: str, args: dict) -> bool:
        if self._approve_all:
            return True
        self._requests.put((name, args))
        return self._answers.get()

    def _ask_approval(self, name: str, args: dict) -> bool:
        con = self.con
        con.status(None)
        what = {"write_file": "salvar", "edit_file": "editar", "run_command": "rodar"}.get(name, name)
        con.line(con.c(f"? Permitir {what}: ", "yellow", "bold") + con.c(describe_action(name, args), "bold"))
        while True:
            ans = self.input(con.c("  [s]im  [n]ão  [t]udo nesta tarefa  [v]er › ", "yellow")).strip().lower()
            if ans in ("v", "ver"):
                con.line(con.c(approval_detail(name, args)[:3000], "gray"))
                continue
            if ans in ("t", "tudo"):
                self._approve_all = True
                ans = "s"
            if ans in ("s", "sim", "y", "yes", "n", "não", "nao", "no", ""):
                con.status("Continuando")
                return ans in ("s", "sim", "y", "yes")
            con.line(con.c("  Responda s, n, t ou v (Enter = não).", "gray"))

    # ------------------------------------------------------------------ estado salvo
    # ------------------------------------------------------------------ contexto
    def context_limit(self) -> int:
        return context_limit(self.settings)

    def context_percent(self) -> int:
        return min(100, round(100 * self.context_used / max(1, self.context_limit())))

    def compact(self) -> str:
        """Pede à IA um resumo da conversa e segue só com ele (libera o contexto)."""
        agent = self.agent
        if agent is None or not agent.has_history():
            return "Nada para compactar."
        box: list[bool] = []
        self.con.status("resumindo a conversa…")
        worker = threading.Thread(target=lambda: box.append(agent.compact(self.plan)), daemon=True)
        worker.start()
        try:
            while worker.is_alive():
                worker.join(0.1)
        except KeyboardInterrupt:      # sem esperar a IA: resumo simples
            agent.stop()
            worker.join(10)
        self.con.status(None)
        before, self.context_used = self.context_percent(), 0
        return f"Conversa compactada (o contexto estava em {before}%)."

    def _ask_from_worker(self, question: str, options: list) -> str:
        if not self.interactive or isinstance(self.rep, JsonReporter):
            return ""                   # fabrica exec: ninguém para responder
        self._requests.put(("ask_user", (question, options)))
        answer = self._answers.get()
        return answer if isinstance(answer, str) else ""

    def _answer_question(self, question: str, options: list) -> str:
        con = self.con
        con.status(None)
        self.rep._end_text()
        con.line(con.c("? ", "yellow", "bold") + con.c(question, "bold"))
        for i, opt in enumerate(options, 1):
            con.line(f"  {con.c(f'[{i}]', 'cyan')} {opt}")
        hint = "número ou sua resposta" if options else "sua resposta"
        ans = self.input(con.c(f"  ({hint}; Enter = deixar a IA decidir) › ", "yellow")).strip()
        if ans.isdigit() and options and 1 <= int(ans) <= len(options):
            ans = options[int(ans) - 1]
        con.status("Continuando")
        return ans

    def save(self):
        try:
            state = load_state(self.root) or ProjectState()
            state.provider = self.settings.provider
            state.model = self.provider_label()
            if self.agent is not None:
                state.messages = self.agent.provider.export_messages()
            state.plan = self.plan
            parts = []
            for role, text in self.rep.transcript[-200:]:
                who = "Você" if role == "user" else html.escape(self.settings.assistant_name or "Ada")
                parts.append(f"<p><b>{who}:</b> {html.escape(text).replace(chr(10), '<br>')}</p>")
            if parts:
                state.chat_html = "".join(parts)
            save_state(self.root, state)
        except OSError:
            pass

    def resume(self) -> str:
        state = load_state(self.root)
        if not state or not state.messages:
            return "Não há conversa salva neste projeto."
        if state.provider == self.settings.provider:
            self._resume_messages = state.messages
        else:
            self._resume_context = resume_prompt(state)
        self.agent = None
        self.plan = state.plan
        return f"Conversa retomada ({state.summary()})."

    # ------------------------------------------------------------------ comandos
    def autofix_local_model(self) -> str | None:
        """Se o servidor ou o modelo configurado não existem, usa o que está instalado (e avisa)."""
        s = self.settings
        if s.provider != "local":
            return None
        try:
            models = local_provider.list_models(s.local_base_url, timeout=3)
        except Exception:
            found = detect_local_server(timeout=2)
            if not found:
                return None
            name, url, models = found
            s.local_base_url = url
            note = f"Servidor local encontrado: {name}."
        else:
            note = ""
        if models and s.local_model not in models:
            old = s.local_model
            s.local_model = pick_model(models, old)
            note += (f" O modelo '{old}' não está instalado; usando '{s.local_model}' "
                     "(troque com /ia ollama <modelo>).")
        if not note:
            return None
        self.store.save(s)
        self._drop_agent_keep_context()
        return note.strip()

    def banner(self):
        con = self.con
        fixed = self.autofix_local_model()
        info = inspect_project(self.root)
        online, why = self.ai_online()
        dot = con.c("● online", "green") if online else con.c("○ " + why, "yellow")
        rows = [con.c(f"✦ {APP_NAME} — terminal {APP_VERSION}", "bold", "cyan"),
                f"IA: {self.provider_label()}  {dot}",
                f"Projeto: {self._short(self.root)} ({info.stack})",
                f"Modo: {MODE_NAMES[self.settings.approval_mode]} • /ajuda mostra os comandos"]
        for r in box(con, rows):
            con.line(r)
        if fixed:
            con.line(con.c(f"  ℹ {fixed}", "cyan"))
        if not (self.root / ".git").exists():
            con.line(con.c("  Dica: este projeto não usa Git; com /commit dá para guardar versões.", "gray"))
        state = load_state(self.root)
        if state and state.messages:
            con.line(con.c(f"  Conversa anterior salva ({state.summary()}) — /retomar para continuar.", "gray"))

    @staticmethod
    def _short(path: Path) -> str:
        home = str(Path.home())
        return "~" + str(path)[len(home):] if str(path).startswith(home) else str(path)

    def command(self, line: str) -> bool:
        """Executa um comando /; devolve False para sair."""
        con = self.con
        parts = line[1:].split()
        cmd, args = (parts[0].lower(), parts[1:]) if parts else ("ajuda", [])
        try:
            if cmd in ("sair", "exit", "quit", "q"):
                return False
            if cmd in ("ajuda", "help", "?"):
                con.line(HELP)
            elif cmd == "ia":
                if args:
                    con.line("IA: " + self.set_ai(args[0], args[1] if len(args) > 1 else ""))
                online, why = self.ai_online()
                con.line(f"IA: {self.provider_label()} " + (con.c("● online", "green") if online
                                                            else con.c("○ " + why, "yellow")))
            elif cmd == "modelos":
                models = self.models()
                current = {"local": self.settings.local_model, "cloud": self.settings.cloud_model}.get(
                    self.settings.provider, self.settings.anthropic_model)
                for m in models:
                    con.line(("  ● " if m == current else "    ") + m)
                if not models:
                    con.line("Nenhum modelo encontrado.")
            elif cmd == "chave":
                self._ask_key()
            elif cmd == "modo":
                if not args or args[0] not in APPROVAL_MODES:
                    con.line("Use: /modo leitura | manual | auto")
                else:
                    self.settings.approval_mode = args[0]
                    self.store.save(self.settings)
                    con.line(f"Modo: {MODE_NAMES[args[0]]}")
            elif cmd == "diff":
                change = args[0] if args else self.last_change or self._last_entry_id()
                if not change:
                    con.line("Nenhuma alteração registrada ainda.")
                else:
                    con.line(colored_diff(con, History(self.root).diff(change)) or "(sem diferenças)")
            elif cmd == "desfazer":
                change = args[0] if args else self.last_change or self._last_entry_id()
                if not change:
                    con.line("Nada para desfazer.")
                elif self.input(f"Desfazer a tarefa {change}? [s/N] ").strip().lower() in ("s", "sim"):
                    files = History(self.root).rollback(change)
                    con.line(con.c(f"↶ Desfeito ({len(files)} arquivo(s)).", "yellow"))
                    self.agent = None
            elif cmd == "historico":
                for e in History(self.root).entries()[:20]:
                    mark = " [desfeita]" if e.rolled_back else ""
                    con.line(f"  {con.c(e.id, 'cyan')}{mark}  {e.summary[:70]}  ({len(e.files)} arquivo(s))")
            elif cmd == "testes":
                self.run_checks()
            elif cmd == "status":
                self.status()
            elif cmd == "commit":
                if not gitops.is_repo(self.root):
                    gitops.init_repo(self.root)
                    con.line("Git iniciado neste projeto.")
                st = gitops.status(self.root)
                h = gitops.commit(self.root, " ".join(args) or gitops.suggest_message(st.files))
                con.line(f"Commit {h} feito." if h else "Nada para guardar.")
            elif cmd == "retomar":
                con.line(self.resume())
            elif cmd == "nova":
                self.agent = None
                self.context_used = 0
                self._resume_context = None
                self._resume_messages = None
                self.plan = []
                con.line("Conversa nova.")
            elif cmd == "plano":
                if not args:
                    con.line("Use: /plano <pedido>   (ex.: /plano adicionar login com senha)")
                    return True
                result = self.run_task(line.split(None, 1)[1], plan_only=True)
                if result.error or result.stopped:
                    return True
                ans = self.input(con.c("Executar este plano? [s/N] ", "yellow", "bold")).strip().lower()
                if ans in ("s", "sim", "y", "yes"):
                    self.run_task(PLAN_GO)
                else:
                    con.line(con.c("Plano não executado. Peça ajustes ou siga com outro pedido.", "gray"))
            elif cmd == "compactar":
                con.line(self.compact())
            elif cmd == "contexto":
                if args:
                    if not args[0].isdigit() or not (0 == int(args[0]) or 2048 <= int(args[0]) <= 2_000_000):
                        con.line("Use: /contexto <tokens>  (ex.: 16384; 0 = automático)")
                        return True
                    self.settings.context_tokens = int(args[0])
                    self.store.save(self.settings)
                limit = self.context_limit()
                con.line(f"Contexto: {fmt_int(self.context_used)} de {fmt_int(limit)} tokens "
                         f"({self.context_percent()}%). Resumo automático em {round(AUTO_COMPACT_AT * 100)}%.")
                if self.settings.provider == "local":
                    con.line(con.c("  O tamanho real vem do servidor (no Ollama: OLLAMA_CONTEXT_LENGTH); "
                                   "use o mesmo número aqui.", "gray"))
            elif cmd == "salvar":
                self.save()
                con.line("Estado salvo em .fabrica/estado.json.")
            else:
                con.line(f"Comando desconhecido: /{cmd}. Veja /ajuda.")
        except (ProviderError, HistoryError, gitops.GitError, OSError) as e:
            con.line(con.c(f"✖ {e}", "red"))
        except Exception as e:  # erro de rede ao listar modelos etc.
            con.line(con.c(f"✖ {type(e).__name__}: {e}", "red"))
        return True

    def _last_entry_id(self) -> str | None:
        entries = History(self.root).entries()
        return entries[0].id if entries else None

    def _ask_key(self):
        s = self.settings
        if s.provider == "local":
            self.con.line("A IA local não usa chave.")
            return
        name = cloud_key_name(s.cloud_service) if s.provider == "cloud" else ANTHROPIC_KEY
        try:
            import getpass
            key = getpass.getpass("Cole a chave (não aparece na tela): ").strip()
        except (EOFError, KeyboardInterrupt):
            return
        if not key or any(c.isspace() for c in key):
            self.con.line(self.con.c("Chave vazia ou com espaços; nada foi salvo.", "red"))
            return
        where = self.secrets.set(name, key)
        self.con.line("Chave guardada " + ("no cofre do sistema." if where == "cofre" else f"em {where} (só você lê)."))
        self.agent = None

    def run_checks(self):
        con = self.con
        plan = checks_mod.plan_checks(self.root)
        box = ToolBox(self.root)
        passed = 0
        counted = 0
        for check in plan:
            con.status(check.name)
            try:
                r = checks_mod.run_check(check, self.root, box)
            except KeyboardInterrupt:
                box.cancel()
                con.status(None)
                con.line(con.c("■ Testes interrompidos.", "yellow"))
                return
            con.status(None)
            if r.status == "SKIP":
                con.line(con.c(f"  – {r.name}: pulado", "gray"))
                continue
            counted += 1
            passed += r.status == "PASS"
            mark = con.c("✔ PASS", "green") if r.status == "PASS" else con.c("✖ FAIL", "red")
            con.line(f"  {mark} {r.name} {con.c(f'({r.duration_s}s)', 'gray')}")
            if r.status == "FAIL":
                for ln in [x for x in r.output.splitlines() if x.strip()][-6:]:
                    con.line(con.c("    │ " + ln[: con.width() - 8], "gray"))
        color = "green" if counted and passed == counted else "yellow"
        con.line(con.c(f"Resultado: {passed}/{counted} PASS", "bold", color))
        if counted and passed < counted:
            self.next_steps = ["Corrija os erros dos testes que falharam e rode os testes de novo"]
            con.line(con.c("Próximos passos: ", "bold") + f"{con.c('[1]', 'cyan')} pedir à assistente para corrigir")

    def status(self):
        con = self.con
        info = inspect_project(self.root)
        online, why = self.ai_online()
        con.line(f"Projeto: {self.root} • {info.stack} • {fmt_int(info.file_count)} arquivos")
        con.line(f"IA: {self.provider_label()} " + ("● online" if online else f"○ {why}"))
        con.line(f"Modo: {MODE_NAMES[self.settings.approval_mode]}")
        if gitops.git_available() and gitops.is_repo(self.root):
            st = gitops.status(self.root)
            con.line(f"Git: branch {st.branch} • {len(st.files)} alteração(ões) sem commit"
                     + (f" • ↑{st.ahead} ↓{st.behind}" if st.upstream else ""))
        spent = self.ledger.spent_today()
        if spent:
            con.line(f"Gasto hoje (nuvem): US$ {spent:.4f}")

    def shell(self, command: str):
        con = self.con
        con.line(con.c(f"$ {command}", "bold"))
        con.status("Rodando")
        try:
            out = ToolBox(self.root).run_command(command)
        except KeyboardInterrupt:
            out = "[interrompido]"
        con.status(None)
        con.line(out)

    # ------------------------------------------------------------------ laço principal
    def repl(self) -> int:
        con = self.con
        self.banner()
        try:
            import readline  # noqa: F401  (setas, histórico de comandos)
            hist = data_dir() / "historico_terminal"
            try:
                readline.read_history_file(hist)
            except OSError:
                pass
            readline.set_history_length(1000)
            readline.set_completer_delims(" \t\n")
            readline.set_completer(self.complete)
            readline.parse_and_bind("tab: complete")
        except ImportError:
            readline = None
        last_ctrl_c = 0.0
        try:
            while True:
                try:
                    text = self._read_prompt()
                except KeyboardInterrupt:
                    if time.monotonic() - last_ctrl_c < 2:
                        break
                    last_ctrl_c = time.monotonic()
                    con.line(con.c("(Ctrl+C de novo ou /sair para sair)", "gray"))
                    continue
                except EOFError:
                    break
                if not text:
                    continue
                if text.startswith("/"):
                    if not self.command(text):
                        break
                    continue
                if text.startswith("!"):
                    self.shell(text[1:].strip())
                    continue
                if text.isdigit() and self.next_steps and 1 <= int(text) <= len(self.next_steps):
                    text = self.next_steps[int(text) - 1]
                    con.line(con.c(f"→ {text}", "cyan"))
                try:
                    self.run_task(text)
                except ProviderError as e:
                    con.status(None)
                    con.line(con.c(f"✖ {e}", "red"))
        finally:
            self.con.status(None)
            self.save()
            if readline is not None:
                try:
                    readline.write_history_file(data_dir() / "historico_terminal")
                except OSError:
                    pass
        con.line(con.c("Até logo! O estado ficou salvo; use /retomar na próxima vez.", "gray"))
        return 0

    def completions(self, line: str, word: str) -> list[str]:
        """Opções do Tab: comandos com /, argumentos de /ia e /modo, e arquivos depois de @."""
        if word.startswith("@"):
            return ["@" + p for p in self._paths(word[1:])]
        before = line[: len(line) - len(word)].split()
        if not before and word.startswith("/"):
            return [c + " " for c in COMMANDS if c.startswith(word)]
        if len(before) == 1 and before[0] in COMMAND_ARGS:
            return [a + " " for a in COMMAND_ARGS[before[0]] if a.startswith(word)]
        return []

    def _paths(self, prefix: str) -> list[str]:
        folder, _, start = prefix.replace("\\", "/").rpartition("/")
        try:
            base = resolve_inside(self.root, folder or ".")
            entries = sorted(base.iterdir(), key=lambda p: p.name.lower())
        except (HistoryError, ValueError, OSError):
            return []
        out = []
        for e in entries:
            if e.name.startswith(start) and e.name not in (".git", ".fabrica", "__pycache__", "node_modules"):
                rel = f"{folder}/{e.name}" if folder else e.name
                out.append(rel + "/" if e.is_dir() else rel)
        return out[:200]

    def complete(self, word: str, state: int):
        try:
            import readline
            options = self.completions(readline.get_line_buffer(), word)
        except Exception:
            return None
        return options[state] if state < len(options) else None

    def _read_prompt(self) -> str:
        # \001 e \002 avisam o readline que as cores não ocupam espaço na linha
        prompt = "\001\033[1;36m\002› \001\033[0m\002" if self.con.color else "› "
        lines = [self.input(prompt)]
        while lines[-1].endswith("\\"):
            lines[-1] = lines[-1][:-1]
            lines.append(self.input("… "))
        return "\n".join(lines).strip()
