"""Fábrica terminal frontend. No Qt imports; shares the desktop engineering core."""
from __future__ import annotations
import argparse
import getpass
from pathlib import Path
import sys

from app.core.paths import data_root
from app.ai.errors import friendly_ai_error
from app.core.workspace import WorkspaceManager
from app.ai.profiles import AIProfile, ProfileManager
from app.ai.router import AIRouter
from app.ai.task_router import TaskRoutingManager
from app.ai.task_policy import TaskPolicyManager
from app.ai.budget import BudgetManager
from app.audit.ai_audit import AIAuditLogger
from app.privacy.global_mode import GlobalAIModeManager
from app.privacy.project_policy import ProjectPrivacyStore
from app.privacy.external_coordinator import ExternalCallCoordinator
from app.agent.service import EngineeringAgent
from app.agent.options import agent_options
from app.ai.external_cli import AGENTS, installed_agents, run_agent


class TerminalApp:
    def __init__(self, home: Path, project: Path, input_fn=None):
        self.home, self.project = Path(home), Path(project).resolve()
        if not self.project.is_dir():
            raise ValueError("A pasta do projeto não existe.")
        self.input = input_fn or input
        config = self.home / "config"
        self.profiles = ProfileManager(config / "ai_profiles.json")
        self.modes = GlobalAIModeManager(config / "global_ai_mode.json")
        self.workspace = WorkspaceManager(self.home / "workspace")
        self.router = AIRouter(
            self.profiles, TaskRoutingManager(config / "task_routes.json"),
            TaskPolicyManager(config / "task_policies.json"),
            BudgetManager(config / "api_budget.json", self.home / "logs/api_spend.json"),
            AIAuditLogger(self.home / "logs/ai_audit.json"), self.modes,
            ProjectPrivacyStore(), lambda: self.project,
        )
        self.ai = ExternalCallCoordinator(self.router, self.confirm_external)
        self.agent = EngineeringAgent(self.ai, **agent_options())
        self.pending = None
        self.baseline = None
        self.last_transaction = None

    def confirm_external(self, request):
        return self.input(f"Enviar contexto para {request.profile_name} / {request.model}? [s/N] ").lower() == "s"

    def launch_agent(self, name, model=None, base_url=None):
        from app.privacy.external_guard import decide_external_call
        mode = self.modes.load()
        decision = decide_external_call(mode, None, ProjectPrivacyStore().load(self.project))
        if not decision.allowed:
            raise RuntimeError(decision.reason)
        if self.input("Abrir CLI externo com acesso ao projeto e políticas próprias? [s/N] ").lower() != "s":
            raise RuntimeError("Abertura cancelada.")
        return run_agent(name, self.project, model=model, base_url=base_url)

    def _snapshot(self, proposal):
        from app.agent.transaction import ChangeTransaction
        import hashlib
        tx = ChangeTransaction(self.project)
        result = {}
        for change in proposal.changes:
            path = tx.validate_relative_path(change.path)
            result[change.path] = hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None
        return result

    def execute(self, line: str):
        command, _, argument = line.strip().partition(" ")
        argument = argument.strip()
        if command in {"/sair", "/exit"}:
            return False
        if command == "/ajuda":
            print("/status /perfis /usar ID /modo offline|hybrid|cloud /analisar PEDIDO\n"
                  "/propor [--arquivos a.py,pasta/] [--teste \"cmd\"] [--exigir-testes] [--sem-regressoes] [--sem-feedback] PEDIDO /diff /aplicar /rejeitar /rollback /gates /agentes /agente NOME\n"
                  "/abrir PASTA /sair — texto sem barra conversa com a IA; Enter envia.")
        elif command == "/status":
            info = self.workspace.inspect_project(self.project)
            print(f"{info.root}\n{info.stack} | {info.file_count} arquivos\n"
                  f"Modo: {self.modes.load().mode} | Perfil: {self.profiles.get_active().name}")
        elif command == "/perfis":
            for p in self.profiles.list_profiles():
                print(f"{p.id} | {p.name} | {p.provider} | {p.model}")
        elif command == "/usar":
            matches = [p for p in self.profiles.list_profiles() if argument in {p.id, p.name}]
            if len(matches) != 1:
                raise ValueError("Escolha o ID ou nome exato mostrado em /perfis.")
            self.profiles.set_active(matches[0].id)
        elif command == "/modo":
            cfg = self.modes.load()
            cfg.mode = argument
            self.modes.save(cfg)
            print(f"Modo: {cfg.mode}")
        elif command == "/abrir":
            root = Path(argument).expanduser().resolve()
            if not root.is_dir():
                raise ValueError("Pasta inexistente.")
            self.project = root
            self.pending = self.baseline = self.last_transaction = None
        elif command == "/analisar":
            print(self.agent.analyze(self.project, argument or "Analise o projeto e seus riscos."))
        elif command == "/propor":
            policy, request = self._parse_propose(argument)
            self.pending = self.baseline = None
            proposal = self.agent.propose(self.project, request, policy=policy)
            if proposal.report is None:   # fail-closed: nunca liberar sem verificar
                from app.agent.safety import verify_proposal
                proposal.report = verify_proposal(self.project, proposal, policy)
            report = proposal.report
            self.pending = proposal
            self.baseline = dict(report.original_hashes)
            print(proposal.summary)
            print(report.describe())
            if report.can_apply:
                print(self.agent.preview_diff(self.project, proposal))
                print("Use /aplicar para revisar e aprovar, ou /rejeitar.")
            else:
                print("Aplicar está BLOQUEADO para esta proposta. Nada foi alterado; use /rejeitar ou refaça o pedido.")
        elif command == "/diff":
            self._require_proposal()
            print(self.agent.preview_diff(self.project, self.pending))
        elif command == "/rejeitar":
            self.pending = self.baseline = None
        elif command == "/aplicar":
            self._require_proposal()
            report = self.pending.report
            if report is not None and not report.can_apply:
                raise RuntimeError(f"Aplicar bloqueado — {report.state}.\n{report.describe()}")
            if self._snapshot(self.pending) != self.baseline:
                raise RuntimeError("Arquivos alterados desde a proposta. Gere uma nova proposta.")
            print(self.agent.preview_diff(self.project, self.pending))
            if report is not None and report.tests != "aprovados":
                print("ATENÇÃO: testes não verificados — a aprovação é só sua.")
            if self.input("Aplicar as alterações exibidas? [s/N] ").lower() == "s":
                # apply() reconfere escopo/verificação e se o original mudou desde a revisão.
                self.last_transaction = self.agent.apply(self.project, self.pending)
                self.pending = self.baseline = None
                print(f"Transação: {self.last_transaction}")
        elif command == "/rollback":
            if not self.last_transaction:
                raise ValueError("Nenhuma transação nesta sessão.")
            if self.input("Restaurar o backup da última transação? [s/N] ").lower() == "s":
                self.agent.rollback(self.project, self.last_transaction)
                self.last_transaction = None
        elif command == "/gates":
            from app.gates.runner import GateRunner
            if self.input("Executar checks e testes do projeto? [s/N] ").lower() == "s":
                info = self.workspace.inspect_project(self.project)
                results = GateRunner().run_all(self.project, info.stack)
                for result in results:
                    print(f"{result.name}: {result.status}\n{result.output}")
        elif command == "/agentes":
            for name, path in installed_agents().items():
                print(f"{name}: {path or 'não instalado'}")
        elif command == "/agente":
            print("Sessão externa: autenticação, ferramentas, permissões e custos pertencem ao CLI escolhido.")
            self.launch_agent(argument)
        elif command.startswith("/"):
            raise ValueError("Comando desconhecido. Use /ajuda.")
        elif line.strip():
            print(self.ai.chat(line))
        return True

    def _parse_propose(self, argument: str):
        """/propor [--arquivos a.py,b/] [--teste "cmd"] [--exigir-testes] [--permitir-testes] PEDIDO"""
        import shlex
        from dataclasses import replace
        from app.agent.safety import ProposalPolicy
        base = replace(self.agent.policy) if hasattr(self.agent, "policy") else ProposalPolicy()
        if not argument.lstrip().startswith("--"):
            if not argument.strip():
                raise ValueError("Informe o pedido após /propor.")
            return base, argument.strip()   # sem opções: o texto todo é o pedido (apóstrofos ok)
        try:
            words = shlex.split(argument, posix=(sys.platform != "win32"))
        except ValueError as exc:
            raise ValueError(f"Aspas não fechadas no pedido: {exc}") from exc
        policy = base
        files, tests, rest = [], [], []
        i = 0
        while i < len(words):
            w = words[i]
            if w in ("--arquivos", "--files") and i + 1 < len(words):
                files += [f for f in words[i + 1].split(",") if f]
                i += 2
            elif w in ("--teste", "--test") and i + 1 < len(words):
                tests.append(tuple(shlex.split(words[i + 1], posix=(sys.platform != "win32"))))
                i += 2
            elif w in ("--exigir-testes", "--require-tests"):
                policy.require_tests = True
                i += 1
            elif w in ("--sem-feedback", "--no-feedback"):
                policy.feedback_rounds = 0
                i += 1
            elif w in ("--sem-regressoes", "--no-regressions"):
                policy.test_mode = "no_regression"
                i += 1
            elif w in ("--permitir-testes", "--allow-tests"):
                policy.allow_protected = True
                i += 1
            else:
                rest = words[i:]
                break
        if files:
            policy = policy.with_files(files)
        if tests:
            policy.test_commands = tuple(tests)
        request = " ".join(rest).strip()
        if not request:
            raise ValueError("Informe o pedido após /propor.")
        return policy, request

    def _require_proposal(self):
        if self.pending is None:
            raise ValueError("Gere uma proposta com /propor primeiro.")

    def loop(self):
        print("FÁBRICA — Terminal | /ajuda para comandos | Ctrl+C cancela; Ctrl+D encerra")
        self.execute("/status")
        while True:
            try:
                if not self.execute(self.input("fabrica> ")):
                    return 0
            except EOFError:
                return 0
            except KeyboardInterrupt:
                print("\nCancelado.")
            except Exception as exc:
                print(f"Erro: {friendly_ai_error(exc)}", file=sys.stderr)


def parser():
    p = argparse.ArgumentParser(description="Fábrica App — terminal Windows/Linux, sem Qt")
    p.add_argument("--home", type=Path, default=data_root(), help="Dados/configuração; ou FABRICA_HOME")
    p.add_argument("--project", type=Path, default=Path.cwd())
    sub = p.add_subparsers(dest="command")
    sub.add_parser("status")
    sub.add_parser("profiles")
    sub.add_parser("agents")
    mode = sub.add_parser("mode")
    mode.add_argument("value", choices=["offline", "hybrid", "cloud"])
    use = sub.add_parser("use")
    use.add_argument("profile")
    add = sub.add_parser("profile-add")
    add.add_argument("--name", required=True)
    add.add_argument("--provider", choices=["ollama", "openai_compatible", "anthropic"], required=True)
    add.add_argument("--url", required=True)
    add.add_argument("--model", required=True)
    add.add_argument("--key", action="store_true", help="Pedir chave oculta e gravar no cofre do SO")
    key = sub.add_parser("key")
    key.add_argument("profile", help="ID do perfil")
    agent = sub.add_parser("agent")
    agent.add_argument("name", choices=AGENTS)
    agent.add_argument("--model", help="Modelo opcional para Aider")
    agent.add_argument("--url", help="Endpoint opcional para Aider")
    for name in ["chat", "analyze", "propose"]:
        cmd = sub.add_parser(name)
        if name == "propose":
            cmd.add_argument("--files", help="Arquivos permitidos, separados por vírgula (pasta/ = prefixo)")
            cmd.add_argument("--test", action="append", default=[],
                             help="Comando de teste aprovado por você (rodado na cópia, sem rede)")
            cmd.add_argument("--require-tests", action="store_true")
            cmd.add_argument("--no-feedback", action="store_true",
                             help="Não faz a segunda rodada com o resultado da verificação")
            cmd.add_argument("--no-regressions", action="store_true",
                             help="Libera se nenhum teste que passava deixar de passar e algum passar a passar")
            cmd.add_argument("--allow-tests", action="store_true", help="Permite alterar arquivos de teste")
        cmd.add_argument("prompt")
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        app = TerminalApp(args.home, args.project)
        if args.command is None:
            return app.loop()
        if args.command == "agent":
            return app.launch_agent(args.name, model=args.model, base_url=args.url)
        if args.command in {"key", "profile-add"}:
            from app.ai.secrets import SecretStore
            if args.command == "key":
                profile = next((p for p in app.profiles.list_profiles() if p.id == args.profile), None)
                if profile is None:
                    raise ValueError("Perfil não encontrado.")
            else:
                profile = AIProfile.create(args.name, args.provider, args.url, args.model, args.key)
            if args.command == "key" or args.key:
                secret = getpass.getpass("Chave de API (oculta): ").strip()
                if not secret:
                    raise ValueError("Chave vazia; nada foi alterado.")
                SecretStore().set(profile.id, secret)
                profile.requires_key = True
            app.profiles.upsert(profile)
            print(f"Perfil salvo: {profile.id}")
            return 0
        commands = {"status": "/status", "profiles": "/perfis", "agents": "/agentes",
                    "mode": "/modo", "use": "/usar", "analyze": "/analisar", "propose": "/propor"}
        if args.command == "chat":
            print(app.ai.chat(args.prompt))
        else:
            argument = getattr(args, "value", getattr(args, "profile", getattr(args, "prompt", "")))
            if args.command == "propose":
                import shlex
                opts = []
                if args.files:
                    opts += ["--arquivos", args.files]
                for t in args.test:
                    opts += ["--teste", t]
                if args.require_tests:
                    opts.append("--exigir-testes")
                if args.no_regressions:
                    opts.append("--sem-regressoes")
                if args.no_feedback:
                    opts.append("--sem-feedback")
                if args.allow_tests:
                    opts.append("--permitir-testes")
                argument = " ".join(shlex.quote(o) for o in opts + [argument]) if opts else argument
                # o pedido pode começar com "--": garante o fim das opções
            app.execute(commands[args.command] + " " + argument)
        return 0
    except (KeyboardInterrupt, EOFError):
        return 130
    except Exception as exc:
        print(f"Erro: {friendly_ai_error(exc)}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
