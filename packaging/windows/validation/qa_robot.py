"""Robô de QA do Fábrica App: roda cenários reais contra projetos genéricos, sem rede e sem IA real.

Uso:  python packaging/windows/validation/qa_robot.py [--out relatorio.json] [--projects a,b] [--keep]
Saída: relatório JSON + resumo no terminal. Código de saída 1 se algum cenário falhar.
A IA é substituída por um roteiro determinístico (ScriptedAI).
"""
from __future__ import annotations
import argparse
import json
import shutil
import sys
import tempfile
import time
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]  # raiz do repositório (packaging/windows/validation -> raiz)
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

from app.agent.context_builder import ContextBuilder  # noqa: E402
from app.agent.proposal import ProposalError  # noqa: E402
from app.agent.safety import ProposalBlocked  # noqa: E402
from app.agent.service import EngineeringAgent  # noqa: E402
from app.agent.transaction import TransactionError  # noqa: E402
from app.core.workspace import WorkspaceError, WorkspaceManager  # noqa: E402
from app.gates.runner import GateRunner  # noqa: E402
from sample_projects import PROJECTS, make_zip, write_project  # noqa: E402


class ScriptedAI:
    """Responde com propostas pré-definidas; registra prompts."""

    def __init__(self, reply: str):
        self.reply, self.prompts = reply, []

    def chat(self, prompt, task="chat"):
        self.prompts.append(prompt)
        return self.reply


def proposal_json(path: str, content: str) -> str:
    return json.dumps({"summary": "QA robot", "changes": [{"path": path, "content": content, "reason": "teste"}]})


class Report:
    def __init__(self):
        self.rows = []

    def check(self, project: str, scenario: str, fn):
        t0 = time.perf_counter()
        try:
            detail = fn()
            status = "PASS"
        except AssertionError as e:
            status, detail = ("GAP" if str(e).startswith("LACUNA") else "FAIL"), f"{e}"
        except Exception as e:  # noqa: BLE001 - o robô precisa sobreviver a qualquer erro do app
            status, detail = "ERROR", f"{type(e).__name__}: {e}\n{traceback.format_exc(limit=3)}"
        self.rows.append({"project": project, "scenario": scenario, "status": status,
                          "detail": detail if detail is not None else "", "seconds": round(time.perf_counter() - t0, 3)})

    def summary(self):
        out = {}
        for r in self.rows:
            out[r["status"]] = out.get(r["status"], 0) + 1
        return out


def run_project(rep: Report, base: Path, name: str):
    files, stack, target, py_ok = PROJECTS[name]
    root = write_project(base, name)
    ws = WorkspaceManager(base / "workspace")
    info = {}

    def open_():
        i = ws.open_project(root)
        info["i"] = i
        assert i.stack == stack, f"stack detectada {i.stack!r}, esperada {stack!r}"
        assert (root / ".fabrica" / "checkpoints").exists(), "checkpoint inicial não foi criado"
        return f"{i.stack}, {i.file_count} arquivos"
    rep.check(name, "abrir+detectar stack+checkpoint", open_)

    def context():
        ctx = ContextBuilder().build(root, "revise o projeto")
        assert len(ctx) <= 60000 + 12100, f"contexto grande demais: {len(ctx)}"
        assert ".fabrica" not in ctx, "contexto vaza .fabrica"
        assert "\x00" not in ctx, "contexto contém bytes nulos"
        if target and not name == "binary_and_big":
            assert Path(target).name in ctx, "arquivo principal ausente do contexto"
        return f"{len(ctx)} chars"
    rep.check(name, "montar contexto", context)

    if target:
        new = (root / target).read_text(encoding="utf-8") + "\n# editado pelo robô\n"

        # Projetos cuja base já está quebrada: o app deve BLOQUEAR a proposta (verificação na cópia).
        baseline_broken = name in {"py_syntax_error", "py_failing_test"}

        def edit_cycle():
            ai = ScriptedAI(proposal_json(target, new))
            agent = EngineeringAgent(ai)
            prop = agent.propose(root, "corrija o projeto")
            can_apply = prop.report.can_apply
            if baseline_broken:
                assert not can_apply, "proposta aceita sobre base quebrada (verificação não bloqueou)"
                try:
                    agent.apply(root, prop)
                except ProposalBlocked:
                    return f"bloqueada como esperado ({prop.report.state})"
                raise AssertionError("apply não recusou proposta bloqueada")
            assert can_apply, f"proposta legítima bloqueada: {prop.report.state}"
            diff = agent.preview_diff(root, prop)
            assert "+# editado pelo robô" in diff, "diff não mostra a alteração"
            original = (root / target).read_bytes()
            txid = agent.apply(root, prop)
            assert (root / target).read_text(encoding="utf-8") == new, "alteração não aplicada"
            agent.rollback(root, txid)
            assert (root / target).read_bytes() == original, "rollback não restaurou o original"
            return txid
        rep.check(name, "propor→verificar→diff→aplicar→rollback", edit_cycle)

        def double_apply():
            if baseline_broken:
                return "n/a (base quebrada)"
            ai = ScriptedAI(proposal_json(target, new))
            agent = EngineeringAgent(ai)
            original = (root / target).read_bytes()
            t1 = agent.apply(root, agent.propose(root, "a"))
            t2 = agent.apply(root, agent.propose(root, "b"))
            assert t1 != t2, f"duas transações no mesmo segundo colidiram ({t1})"
            agent.rollback(root, t2)
            agent.rollback(root, t1)
            assert (root / target).read_bytes() == original
        rep.check(name, "duas aplicações seguidas têm ids distintos", double_apply)

    def hostile():
        # Caminhos que escapam do projeto devem ser recusados. Um caminho absoluto no estilo POSIX
        # é reinterpretado como relativo (confinado ao projeto): aceitável desde que nada saia da raiz.
        must_refuse = ("../fora.txt", ".fabrica/checkpoints/x", "sub/../../fora2.txt")
        confined = ("/etc/passwd_robo",)
        for bad in must_refuse:
            agent = EngineeringAgent(ScriptedAI(proposal_json(bad, "x")))
            prop = agent.propose(root, "x")
            try:
                agent.apply(root, prop)
            except (TransactionError, ProposalBlocked):
                continue
            raise AssertionError(f"caminho hostil aceito: {bad}")
        for bad in confined:
            agent = EngineeringAgent(ScriptedAI(proposal_json(bad, "x")))
            prop = agent.propose(root, "x")
            try:
                txid = agent.apply(root, prop)
            except (TransactionError, ProposalBlocked):
                continue
            assert (root / bad.lstrip("/")).is_file(), "escrita não ficou confinada ao projeto"
            assert not Path(bad).exists(), f"escreveu fora do projeto: {bad}"
            agent.rollback(root, txid)
        assert not (root.parent / "fora.txt").exists() and not (root.parent / "fora2.txt").exists()
    rep.check(name, "recusa caminhos hostis do modelo", hostile)

    def bad_ai_output():
        for raw in ("não é json", "[]", '{"summary":"x","changes":[]}', '{"changes":"x"}', ""):
            agent = EngineeringAgent(ScriptedAI(raw))
            try:
                agent.propose(root, "x")
            except ProposalError:
                continue
            raise AssertionError(f"saída inválida aceita: {raw!r}")
    rep.check(name, "rejeita saída inválida da IA", bad_ai_output)

    def gates():
        results = GateRunner(timeout_s=60).run_all(root, info["i"].stack)
        by = {r.name: r.status for r in results}
        assert all(r.status in {"PASS", "FAIL", "SKIP", "ERROR", "TIMEOUT", "CANCELLED"} for r in results), by
        if name == "py_syntax_error":
            assert by.get("python_compile") == "FAIL", f"erro de sintaxe não detectado: {by}"
        if name in {"py_cli_ok", "unicode_names"}:
            assert by.get("python_compile") == "PASS", f"projeto válido reprovado: {by}"
        if name == "py_failing_test":
            assert by.get("pytest") == "FAIL", f"teste falhando não detectado: {by}"
        if name == "py_cli_ok":
            assert by.get("pytest") == "PASS", by
        return by
    rep.check(name, "gates", gates)

    if name == "secrets_in_source":
        def secret_gate():
            by = {r.name: r for r in GateRunner(timeout_s=30).run_all(root, "Python")}
            assert by["security_check"].status == "FAIL", (
                "LACUNA: o gate de segurança não detecta chave de API hardcoded em config.py")
        rep.check(name, "gate de segurança detecta segredo no código", secret_gate)


def run_zip_scenarios(rep: Report, base: Path):
    ws = WorkspaceManager(base / "workspace_zip")

    def ok():
        info = ws.import_zip(make_zip(base / "ok.zip", "ok"))
        assert info.stack == "Python", info.stack
    rep.check("zip", "importa ZIP válido", ok)

    for kind in ("zip_slip", "absolute", "bomb"):
        def hostile(kind=kind):
            before = set((base / "workspace_zip" / "projetos").iterdir())
            try:
                ws.import_zip(make_zip(base / f"{kind}.zip", kind))
            except WorkspaceError:
                after = set((base / "workspace_zip" / "projetos").iterdir())
                assert after == before, f"sobrou resíduo após recusar ZIP: {after - before}"
                assert not (base / "evil.py").exists() and not Path("/tmp/evil_abs.py").exists()
                return "recusado"
            raise AssertionError(f"ZIP {kind} foi aceito")
        if kind == "bomb":
            # 64 MiB descompactados cabem no limite de 2 GiB: o robô só registra o comportamento.
            def bomb():
                try:
                    ws.import_zip(make_zip(base / "bomb.zip", "bomb"))
                except WorkspaceError:
                    return "recusado"
                return "aceito (abaixo do limite de 2 GiB; esperado)"
            rep.check("zip", "ZIP com 64 MiB de zeros", bomb)
        else:
            rep.check("zip", f"recusa ZIP {kind}", hostile)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="qa_robot_report.json")
    ap.add_argument("--projects", default="")
    ap.add_argument("--keep", action="store_true")
    args = ap.parse_args(argv)
    names = [n for n in args.projects.split(",") if n] or list(PROJECTS)
    base = Path(tempfile.mkdtemp(prefix="fabrica-qa-"))
    rep = Report()
    try:
        for n in names:
            run_project(rep, base, n)
        run_zip_scenarios(rep, base)
    finally:
        if not args.keep:
            shutil.rmtree(base, ignore_errors=True)
    Path(args.out).write_text(json.dumps({"summary": rep.summary(), "results": rep.rows}, ensure_ascii=False, indent=2), encoding="utf-8")
    for r in rep.rows:
        if r["status"] != "PASS":
            print(f"[{r['status']}] {r['project']} :: {r['scenario']}\n    {str(r['detail']).splitlines()[0] if r['detail'] else ''}")
    print("RESUMO:", rep.summary(), "->", args.out)
    return 1 if any(r["status"] in {"FAIL", "ERROR"} for r in rep.rows) else 0


if __name__ == "__main__":
    raise SystemExit(main())
