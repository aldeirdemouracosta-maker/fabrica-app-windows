"""
Saída do terminal no estilo Codex: indicador "Pensando… 12s", cada ação numa linha com o fim da
saída dos comandos, plano em checklist, diff colorido e um resumo no fim da tarefa.

Funciona sem cores nem animação quando a saída não é um terminal (pipes, CI, arquivos de log).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
import threading
import time

SPIN = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
CODES = {"bold": "1", "dim": "2", "italic": "3", "red": "31", "green": "32", "yellow": "33", "blue": "34",
         "magenta": "35", "cyan": "36", "gray": "90"}
TOOL_LABELS = {"list_dir": "Listando", "read_file": "Lendo", "search": "Procurando", "glob": "Achando arquivos",
               "write_file": "Escrevendo", "edit_file": "Editando", "run_command": "Rodando"}
PLAN_ICONS = {"concluido": ("✔", "green"), "em_andamento": ("◐", "cyan"), "pendente": ("○", "gray")}
EXIT_RE = re.compile(r"\[código de saída: (-?\d+)([^\]]*)\]\s*$")


ANSI_RE = re.compile(r"\033\[[\d;]*m")


def visible_len(text: str) -> int:
    return len(ANSI_RE.sub("", text))


def box(con: "Console", rows: list[str]) -> list[str]:
    """Quadro com bordas dos dois lados, do tamanho do conteúdo (limitado à largura do terminal)."""
    inner = min(max(visible_len(r) for r in rows), con.width() - 4)
    out = [con.c("╭" + "─" * (inner + 2) + "╮", "gray")]
    for r in rows:
        if visible_len(r) > inner:
            r = ANSI_RE.sub("", r)[: inner - 1] + "…"
        out.append(con.c("│ ", "gray") + r + " " * (inner - visible_len(r)) + con.c(" │", "gray"))
    out.append(con.c("╰" + "─" * (inner + 2) + "╯", "gray"))
    return out


def fmt_elapsed(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 60}m {s % 60:02d}s" if s >= 60 else f"{s}s"


def fmt_int(n: int) -> str:
    return f"{n:,}".replace(",", ".")


class Console:
    """Escreve no terminal com segurança entre threads e mantém a linha de status animada."""

    def __init__(self, out=None, color: bool | None = None, animate: bool | None = None):
        self.out = out or sys.stdout
        tty = bool(getattr(self.out, "isatty", lambda: False)())
        self.color = (tty and "NO_COLOR" not in os.environ) if color is None else color
        self.animate = tty if animate is None else animate
        self.lock = threading.RLock()
        self._status: str | None = None
        self._status_since = 0.0
        self._drawn = False
        self._at_line_start = True
        self._last_write = 0.0
        self._thread: threading.Thread | None = None

    # ------------------------------------------------------------------ texto
    def c(self, text: str, *styles: str) -> str:
        if not self.color or not styles:
            return text
        return f"\033[{';'.join(CODES[s] for s in styles)}m{text}\033[0m"

    def width(self) -> int:
        return max(40, min(shutil.get_terminal_size((100, 24)).columns, 120))

    def write(self, text: str):
        if not text:
            return
        with self.lock:
            self._clear_status()
            self.out.write(text)
            self.out.flush()
            self._at_line_start = text.endswith("\n")
            self._last_write = time.monotonic()

    def line(self, text: str = ""):
        with self.lock:
            if not self._at_line_start:
                self.write("\n")
            self.write(text + "\n")

    def newline_if_needed(self):
        with self.lock:
            if not self._at_line_start:
                self.write("\n")

    # ------------------------------------------------------------------ status animado
    def status(self, text: str | None):
        with self.lock:
            if text != self._status:
                self._status_since = time.monotonic()
            self._status = text
            if text is None:
                self._clear_status()
        if text and self.animate and (self._thread is None or not self._thread.is_alive()):
            self._thread = threading.Thread(target=self._spin, daemon=True)
            self._thread.start()

    def _clear_status(self):
        if self._drawn:
            self.out.write("\r\033[K")
            self._drawn = False

    def _spin(self):
        i = 0
        while self._status is not None:
            time.sleep(0.1)
            with self.lock:
                if self._status is None or not self._at_line_start:
                    continue
                if time.monotonic() - self._last_write < 0.35:
                    continue
                elapsed = fmt_elapsed(time.monotonic() - self._status_since)
                text = f"{SPIN[i % len(SPIN)]} {self._status}… {elapsed} • Ctrl+C interrompe"
                self.out.write("\r\033[K" + self.c(text[: self.width() - 1], "cyan"))
                self.out.flush()
                self._drawn = True
                i += 1


class Reporter:
    """Transforma os eventos do agente em linhas de progresso legíveis."""

    def __init__(self, console: Console, assistant: str = "Ada"):
        self.con = console
        self.name = assistant
        self._speaking = False
        self.t0 = time.monotonic()
        self.transcript: list[tuple[str, str]] = []
        self._buffer = ""

    # ------------------------------------------------------------------ ciclo da tarefa
    def task_start(self, request: str):
        self.t0 = time.monotonic()
        self._speaking = False
        self.transcript.append(("user", request))
        self.con.status("Pensando")

    def on_text(self, delta: str):
        if not delta:
            return
        if not self._speaking:
            self.con.newline_if_needed()
            self.con.write(self.con.c(f"{self.name} › ", "bold", "cyan"))
            self._speaking = True
            self._buffer = ""
        self._buffer += delta
        self.con.status("Escrevendo")
        self.con.write(delta)

    def _end_text(self):
        if self._speaking:
            self.con.newline_if_needed()
            self.transcript.append(("assistant", self._buffer))
            self._speaking = False

    def on_tool(self, name: str, detail: str, args: dict | None = None):
        self._end_text()
        con = self.con
        label = TOOL_LABELS.get(name, name)
        shown = detail if len(detail) <= con.width() - 14 else detail[: con.width() - 15] + "…"
        extra = ""
        if name == "write_file" and args:
            extra = con.c(f" ({len(str(args.get('content', '')).splitlines())} linhas)", "gray")
        con.line(f"{con.c('•', 'cyan')} {label} {con.c(shown, 'bold')}{extra}")
        if name == "edit_file" and args:
            old = str(args.get("old_text", "")).splitlines()
            new = str(args.get("new_text", "")).splitlines()
            for sign, color, lines in (("-", "red", old), ("+", "green", new)):
                for ln in lines[:6]:
                    con.line("  " + con.c(f"{sign} {ln}"[: con.width() - 4], color))
                if len(lines) > 6:
                    con.line(con.c(f"  {sign} … mais {len(lines) - 6} linha(s)", color, "italic"))
        con.status(f"{label} {detail[:40]}")

    def on_tool_result(self, name: str, ok: bool, output: str):
        con = self.con
        if name == "run_command":
            text = output.rstrip()
            m = EXIT_RE.search(text)
            code = int(m.group(1)) if m else None
            body = EXIT_RE.sub("", text).rstrip()
            lines = [ln for ln in body.splitlines() if ln.strip()]
            shown_lines = [] if code is None else lines
            if code is not None and len(lines) > 5:
                con.line(con.c(f"  │ … {len(lines) - 5} linha(s) antes", "gray", "italic"))
            for ln in shown_lines[-5:]:
                con.line(con.c("  │ " + ln[: con.width() - 6], "gray"))
            extra = m.group(2).strip(" —") if m and m.group(2) else ""
            if code is None:          # recusado, bloqueado no modo leitura etc.: não chegou a rodar
                con.line("  └ " + con.c("✖ " + (lines[0] if lines else "não executado")[: con.width() - 8], "red"))
            elif code == 0:
                con.line("  └ " + con.c("✔ ok", "green") + con.c(" (código 0)", "gray"))
            else:
                con.line("  └ " + con.c(f"✖ código {code}", "red") + (con.c(f" — {extra}", "red") if extra else ""))
        elif not ok:
            first = output.splitlines()[0] if output else "falhou"
            con.line("  └ " + con.c("✖ " + first[: con.width() - 8], "red"))
        con.status("Pensando no próximo passo")

    def on_plan(self, steps: list):
        self._end_text()
        con = self.con
        done = sum(1 for s in steps if s.get("status") == "concluido")
        con.line(con.c(f"☰ Plano ({done}/{len(steps)})", "bold"))
        for st in steps:
            icon, color = PLAN_ICONS.get(st.get("status"), PLAN_ICONS["pendente"])
            text = str(st.get("text", ""))
            con.line(f"  {con.c(icon, color)} " + (con.c(text, "gray") if st.get("status") == "concluido" else text))

    def on_notice(self, msg: str):
        self._end_text()
        self.con.line(self.con.c(f"  ⚠ {msg}", "yellow"))

    def on_info(self, msg: str):
        self._end_text()
        self.con.line(self.con.c(f"  ℹ {msg}", "cyan"))

    def task_end(self, result, diff_stats: list[tuple[str, int, int]] | None = None):
        self._end_text()
        con = self.con
        con.status(None)
        if result.error:
            con.line(con.c("✖ Não foi possível concluir: ", "red", "bold") + con.c(result.error, "red"))
        elif result.stopped:
            con.line(con.c("■ Interrompido.", "yellow") + " As mudanças feitas até aqui podem ser desfeitas com /desfazer.")
        if diff_stats:
            con.line(con.c("Arquivos alterados:", "bold"))
            for path, add, rem in diff_stats:
                con.line(f"  {path} " + con.c(f"+{add}", "green") + " " + con.c(f"−{rem}", "red"))
        tokens = result.input_tokens + result.output_tokens
        cost = f" • US$ {result.cost_usd:.4f}" if result.cost_usd else ""
        summary = (f" Trabalhou {fmt_elapsed(time.monotonic() - self.t0)} • {result.steps} etapa(s) • "
                   f"{fmt_int(tokens)} tokens{cost} ")
        con.line(con.c("─" * 2 + summary + "─" * max(2, con.width() - len(summary) - 2), "gray"))


class JsonReporter(Reporter):
    """Um evento JSON por linha (fabrica exec --json), para scripts e automações."""

    def _emit(self, **event):
        self.con.write(json.dumps(event, ensure_ascii=False) + "\n")

    def task_start(self, request):
        self.t0 = time.monotonic()
        self._emit(type="inicio", pedido=request)

    def on_text(self, delta):
        self._buffer = getattr(self, "_buffer", "") + delta

    def _end_text(self):
        if getattr(self, "_buffer", ""):
            self._emit(type="texto", texto=self._buffer)
            self._buffer = ""

    def on_tool(self, name, detail, args=None):
        self._end_text()
        self._emit(type="ferramenta", nome=name, detalhe=detail)

    def on_tool_result(self, name, ok, output):
        self._emit(type="resultado", nome=name, ok=ok, saida=output[-4000:])

    def on_plan(self, steps):
        self._end_text()
        self._emit(type="plano", passos=steps)

    def on_notice(self, msg):
        self._emit(type="aviso", texto=msg)

    def on_info(self, msg):
        self._emit(type="info", texto=msg)

    def task_end(self, result, diff_stats=None):
        self._end_text()
        self._emit(type="fim", ok=not result.error and not result.stopped, erro=result.error,
                   interrompido=result.stopped, etapas=result.steps,
                   tokens=result.input_tokens + result.output_tokens, custo_usd=result.cost_usd,
                   arquivos=result.changed_files, segundos=round(time.monotonic() - self.t0, 1),
                   resposta=result.final_text)


def diff_stats(diff: str) -> list[tuple[str, int, int]]:
    stats: dict[str, list[int]] = {}
    current = None
    for line in diff.splitlines():
        if line.startswith("+++ "):
            current = line[4:].removeprefix("b/").strip()
            stats.setdefault(current, [0, 0])
        elif current and line.startswith("+") and not line.startswith("+++"):
            stats[current][0] += 1
        elif current and line.startswith("-") and not line.startswith("---"):
            stats[current][1] += 1
    return [(p, a, r) for p, (a, r) in stats.items()]


def colored_diff(con: Console, diff: str) -> str:
    out = []
    for line in diff.splitlines():
        if line.startswith(("+++", "---")):
            out.append(con.c(line, "bold"))
        elif line.startswith("@@"):
            out.append(con.c(line, "magenta"))
        elif line.startswith("+"):
            out.append(con.c(line, "green"))
        elif line.startswith("-"):
            out.append(con.c(line, "red"))
        else:
            out.append(con.c(line, "gray"))
    return "\n".join(out)
