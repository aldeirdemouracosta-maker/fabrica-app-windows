"""Diálogo "Atualização": novidades do Fábrica, das dependências e de repositórios."""
from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QTabWidget, QWidget,
    QPlainTextEdit, QListWidget, QSplitter, QMessageBox, QInputDialog,
)

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices

from app.core.background import BackgroundTask
from app.update.self_update import SelfUpdater
from app.update.similar import comment_prompt, find_similar, github_token


class UpdatesDialog(QDialog):
    """``check_fn()`` roda as verificações (em segundo plano) e devolve um UpdateReport.
    ``summarize_fn(texto)`` pede um resumo à IA local (ou None para desativar).
    Se o usuário pedir "Atualizar com o agente", ``agent_goal`` fica preenchido."""

    def __init__(self, report, check_fn, repo_store, app_root, summarize_fn=None,
                 confirm_online=lambda: True, parent=None, project_root=None, ai_chat=None):
        super().__init__(parent)
        self.report = report
        self.check_fn = check_fn
        self.repo_store = repo_store
        self.app_root = app_root
        self.summarize_fn = summarize_fn
        self.confirm_online = confirm_online
        self.agent_goal = None
        self.task = None
        self.project_root = project_root
        self.ai_chat = ai_chat
        self.similar = None
        self.setWindowTitle("Atualização e melhorias")
        self.resize(940, 600)

        outer = QVBoxLayout(self)
        top = QHBoxLayout()
        self.status = QLabel()
        self.status.setWordWrap(True)
        top.addWidget(self.status, 1)
        self.check_btn = QPushButton("Verificar agora")
        self.check_btn.clicked.connect(self.check_now)
        top.addWidget(self.check_btn)
        outer.addLayout(top)

        self.tabs = QTabWidget()
        outer.addWidget(self.tabs, 1)
        self._build_app_tab()
        self._build_deps_tab()
        self._build_repos_tab()
        self._build_similar_tab()

        bottom = QHBoxLayout()
        self.summary_btn = QPushButton("Resumir com a IA local")
        self.summary_btn.clicked.connect(self.summarize)
        self.summary_btn.setEnabled(summarize_fn is not None)
        bottom.addWidget(self.summary_btn)
        bottom.addStretch()
        close = QPushButton("Fechar")
        close.clicked.connect(self.reject)
        bottom.addWidget(close)
        outer.addLayout(bottom)
        self.summary = QPlainTextEdit()
        self.summary.setReadOnly(True)
        self.summary.setMaximumHeight(140)
        self.summary.setPlaceholderText("Resumo da IA aparece aqui.")
        outer.addWidget(self.summary)
        self.render()

    # ----- montagem -----

    def _build_app_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        self.app_text = QPlainTextEdit()
        self.app_text.setReadOnly(True)
        lay.addWidget(self.app_text, 1)
        self.app_btn = QPushButton("Atualizar o Fábrica (git pull)")
        self.app_btn.clicked.connect(self.update_app)
        lay.addWidget(self.app_btn)
        self.tabs.addTab(w, "Fábrica")

    def _build_deps_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        split = QSplitter()
        self.deps_list = QListWidget()
        self.deps_list.currentRowChanged.connect(self._show_dep)
        split.addWidget(self.deps_list)
        self.dep_text = QPlainTextEdit()
        self.dep_text.setReadOnly(True)
        split.addWidget(self.dep_text)
        split.setSizes([380, 520])
        lay.addWidget(split, 1)
        self.agent_btn = QPushButton("Atualizar com o agente (gera DIFF para aprovar)")
        self.agent_btn.clicked.connect(self.update_with_agent)
        lay.addWidget(self.agent_btn)
        self.tabs.addTab(w, "Dependências do projeto")

    def _build_repos_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        split = QSplitter()
        self.repo_list = QListWidget()
        self.repo_list.currentRowChanged.connect(self._show_repo)
        split.addWidget(self.repo_list)
        self.repo_text = QPlainTextEdit()
        self.repo_text.setReadOnly(True)
        split.addWidget(self.repo_text)
        split.setSizes([380, 520])
        lay.addWidget(split, 1)
        row = QHBoxLayout()
        for label, fn in (("Adicionar…", self.add_repo), ("Remover", self.remove_repo),
                          ("Marcar como visto", self.mark_seen)):
            b = QPushButton(label)
            b.clicked.connect(fn)
            row.addWidget(b)
        lay.addLayout(row)
        self.tabs.addTab(w, "Repositórios acompanhados")

    def _build_similar_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        row = QHBoxLayout()
        self.similar_info = QLabel(
            "A IA local descreve o projeto aberto e só as palavras-chave são buscadas no "
            "GitHub, GitLab e Codeberg (o código não sai da máquina).")
        self.similar_info.setWordWrap(True)
        row.addWidget(self.similar_info, 1)
        self.similar_btn = QPushButton("Buscar projetos parecidos")
        self.similar_btn.clicked.connect(self.search_similar)
        self.similar_btn.setEnabled(self.project_root is not None)
        row.addWidget(self.similar_btn)
        lay.addLayout(row)
        split = QSplitter()
        self.similar_list = QListWidget()
        self.similar_list.currentRowChanged.connect(self._show_similar)
        self.similar_list.itemDoubleClicked.connect(lambda _i: self.open_similar())
        split.addWidget(self.similar_list)
        self.similar_text = QPlainTextEdit()
        self.similar_text.setReadOnly(True)
        split.addWidget(self.similar_text)
        split.setSizes([420, 480])
        lay.addWidget(split, 1)
        buttons = QHBoxLayout()
        self.open_similar_btn = QPushButton("Abrir no navegador")
        self.open_similar_btn.clicked.connect(self.open_similar)
        self.comment_btn = QPushButton("Comentar com a IA: o que vale reaproveitar?")
        self.comment_btn.clicked.connect(self.comment_similar)
        for b in (self.open_similar_btn, self.comment_btn):
            b.setEnabled(False)
            buttons.addWidget(b)
        lay.addLayout(buttons)
        if self.project_root is None:
            self.similar_text.setPlainText("Abra um projeto para buscar projetos parecidos.")
        self.tabs.addTab(w, "Projetos parecidos")

    # ----- exibição -----

    def render(self):
        r = self.report
        if r is None:
            self.status.setText("Ainda não verificado. Clique em \"Verificar agora\".")
        else:
            self.status.setText(f"Última verificação: {r.checked_at} • {r.count()} novidade(s).")
        app = r.app if r else None
        if app is None:
            self.app_text.setPlainText("Sem dados.")
            self.app_btn.setEnabled(False)
        elif not app.ok:
            self.app_text.setPlainText(f"Não foi possível verificar: {app.error}")
            self.app_btn.setEnabled(False)
        elif not app.available:
            self.app_text.setPlainText(f"O Fábrica está atualizado (ramo {app.branch}).")
            self.app_btn.setEnabled(False)
        else:
            extra = "\n\n⚠ Há alterações locais: a atualização será recusada." if app.local_changes else ""
            self.app_text.setPlainText(
                f"{app.available} commit(s) novo(s) no ramo {app.branch}:\n\n" + "\n".join(app.commits) + extra)
            self.app_btn.setEnabled(not app.local_changes)

        self.deps_list.clear()
        self.deps = sorted(r.deps if r else [], key=lambda d: (not d.vulns, not d.outdated, d.name.lower()))
        for d in self.deps:
            mark = "⚠" if d.vulns else ("↑" if d.outdated else ("?" if not d.current else "✓"))
            self.deps_list.addItem(f"{mark} {d.name} {d.current or d.spec} → {d.latest or '?'}")
        if not self.deps:
            self.dep_text.setPlainText("Nenhum projeto aberto ou nenhum manifesto reconhecido."
                                       if not (r and r.project) else "Nenhuma dependência encontrada.")
        else:
            self.deps_list.setCurrentRow(0)

        self.repo_list.clear()
        self.repos = r.repos if r else []
        for s in self.repos:
            mark = "★" if s.new_tag else ("•" if s.new_commits else "✓")
            self.repo_list.addItem(f"{mark} {s.repo.name} {s.latest_tag}" + (" (erro)" if s.error else ""))
        if self.repos:
            self.repo_list.setCurrentRow(0)
        else:
            self.repo_text.setPlainText("Nenhum repositório acompanhado. Use \"Adicionar…\".")

    def _show_dep(self, row):
        if not (0 <= row < len(self.deps)):
            self.agent_btn.setEnabled(False)
            return
        d = self.deps[row]
        lines = [f"{d.name} ({d.ecosystem}) — {d.file}", f"No manifesto: {d.spec}",
                 f"Em uso: {d.current or 'desconhecida (versão não fixada e sem venv/lock)'}",
                 f"Última: {d.latest or '?'}"]
        if d.vulns:
            lines.append(f"\n⚠ {len(d.vulns)} falha(s) de segurança conhecida(s):")
            for v in d.vulns:
                fixed = f" — corrigida em {', '.join(v.fixed)}" if v.fixed else ""
                lines.append(f"- {v.id}: {v.summary}{fixed}")
        if d.error:
            lines.append(f"\nObs.: {d.error}")
        self.dep_text.setPlainText("\n".join(lines))
        self.agent_btn.setEnabled(bool(d.vulns or d.outdated))

    def _show_repo(self, row):
        if not (0 <= row < len(self.repos)):
            return
        s = self.repos[row]
        lines = [f"{s.repo.name} — {s.repo.url}"]
        if s.error:
            lines.append(f"Erro: {s.error}")
        lines.append(f"Última versão (tag): {s.latest_tag or '—'}"
                     + (" (NOVA)" if s.new_tag else "") + f"  • visto: {s.repo.seen_tag or '—'}")
        lines.append(f"Commit atual: {s.head or '—'}" + (" (novos commits)" if s.new_commits else ""))
        lines += s.notes
        if s.release_title or s.release_notes:
            lines += ["", f"Notas da versão: {s.release_title}", s.release_url, "", s.release_notes]
        self.repo_text.setPlainText("\n".join(lines))

    # ----- ações -----

    def _busy(self, busy, text=""):
        for b in (self.check_btn, self.summary_btn):
            b.setEnabled(not busy and (b is not self.summary_btn or self.summarize_fn is not None))
        if text:
            self.status.setText(text)

    def check_now(self):
        if self.task is not None or not self.confirm_online():
            return
        self._busy(True, "Verificando (git, registros de pacotes, OSV)…")
        self.task = BackgroundTask(self.check_fn, self)
        self.task.succeeded.connect(self._checked)
        self.task.failed.connect(lambda e: (self._done_task(), self.status.setText(f"Falha: {e}")))
        self.task.start()

    def _done_task(self):
        self.task = None
        self._busy(False)

    def _checked(self, report):
        self._done_task()
        self.report = report
        self.render()

    def update_app(self):
        if QMessageBox.question(self, "Atualizar o Fábrica",
                                "Baixar e aplicar a nova versão do Fábrica (git pull)?") != QMessageBox.Yes:
            return
        ok, msg = SelfUpdater(self.app_root).apply()
        (QMessageBox.information if ok else QMessageBox.warning)(self, "Atualizar o Fábrica", msg)

    def update_with_agent(self):
        row = self.deps_list.currentRow()
        if not (0 <= row < len(self.deps)):
            return
        d = self.deps[row]
        target = d.latest
        fixes = sorted({f for v in d.vulns for f in v.fixed})
        why = (f"corrigir {len(d.vulns)} falha(s) de segurança ({', '.join(v.id for v in d.vulns[:5])})"
               if d.vulns else "usar a versão mais recente")
        self.agent_goal = (
            f"Atualize a dependência {d.name} ({d.ecosystem}) no arquivo {d.file} de "
            f"'{d.spec}' para a versão {target} para {why}"
            + (f"; versões com correção: {', '.join(fixes)}" if fixes else "")
            + ". Mantenha o formato do arquivo. Se a API da biblioteca mudou, ajuste o código. "
            "Observação: os testes rodam com as versões já instaladas (sem rede)."
        )
        self.accept()

    def add_repo(self):
        url, ok = QInputDialog.getText(self, "Acompanhar repositório",
                                       "URL do repositório (GitHub, GitLab, Codeberg ou qualquer git):")
        if not ok or not url.strip():
            return
        try:
            self.repo_store.add(url)
        except ValueError as e:
            QMessageBox.warning(self, "Repositório", str(e))
            return
        self.status.setText("Repositório adicionado. Clique em \"Verificar agora\".")

    def remove_repo(self):
        row = self.repo_list.currentRow()
        if 0 <= row < len(self.repos):
            self.repo_store.remove(self.repos[row].repo.url)
            self.repos.pop(row)
            self.repo_list.takeItem(row)

    def mark_seen(self):
        row = self.repo_list.currentRow()
        if 0 <= row < len(self.repos):
            s = self.repos[row]
            self.repo_store.mark_seen(s.repo.url, s.latest_tag, s.head)
            s.repo.seen_tag, s.repo.seen_head = s.latest_tag or s.repo.seen_tag, s.head or s.repo.seen_head
            self.render()

    # ----- projetos parecidos -----

    def search_similar(self):
        if self.task is not None or self.project_root is None or not self.confirm_online():
            return
        root, ai_chat = self.project_root, self.ai_chat
        self._busy(True, "Descrevendo o projeto com a IA e buscando projetos parecidos…")
        self.similar_btn.setEnabled(False)
        self.task = BackgroundTask(
            lambda: find_similar(root, ai_chat, github_token=github_token()), self)
        self.task.succeeded.connect(self._similar_found)
        self.task.failed.connect(lambda e: (self._done_task(), self.similar_btn.setEnabled(True),
                                            self.similar_text.setPlainText(f"Falha: {e}")))
        self.task.start()

    def _similar_found(self, result):
        self._done_task()
        self.similar_btn.setEnabled(True)
        self.similar = result
        prof = result.profile
        origin = "IA local" if prof.from_ai else "sem IA (nome da pasta e dependências)"
        self.similar_info.setText(
            f"Projeto: {prof.description or '—'}\nPalavras-chave ({origin}): {', '.join(prof.keywords)}"
            + (f" • linguagem: {prof.language}" if prof.language else ""))
        self.status.setText(f"{len(result.repos)} projeto(s) encontrado(s)."
                            + (" Avisos: " + "; ".join(result.errors) if result.errors else ""))
        self.similar_list.clear()
        for r in result.repos:
            self.similar_list.addItem(f"★{r.stars}  {r.name}  ({r.source})")
        self.comment_btn.setEnabled(bool(result.repos) and self.summarize_fn is not None)
        if result.repos:
            self.similar_list.setCurrentRow(0)
        else:
            self.similar_text.setPlainText("Nada encontrado." + ("\n" + "\n".join(result.errors)
                                                                  if result.errors else ""))

    def _show_similar(self, row):
        repos = self.similar.repos if self.similar else []
        if not (0 <= row < len(repos)):
            self.open_similar_btn.setEnabled(False)
            return
        r = repos[row]
        self.open_similar_btn.setEnabled(True)
        self.similar_text.setPlainText(
            f"{r.name} ({r.source})\n{r.url}\n\n{r.description or '(sem descrição)'}\n\n"
            f"Estrelas: {r.stars}\nLicença: {r.license or 'não informada'}\n"
            f"Linguagem: {r.language or '—'}\nÚltima atividade: {r.updated[:10] or '—'}\n"
            f"Relevância: {r.score}")

    def open_similar(self):
        row = self.similar_list.currentRow()
        if self.similar and 0 <= row < len(self.similar.repos):
            url = self.similar.repos[row].url
            if url.startswith("https://"):
                QDesktopServices.openUrl(QUrl(url))

    def comment_similar(self):
        if not self.similar or not self.similar.repos or self.task is not None:
            return
        prompt = comment_prompt(self.similar)
        self._busy(True, "IA local comentando os projetos encontrados…")
        self.summary.setPlainText("…")
        self.task = BackgroundTask(lambda: self.summarize_fn(prompt), self)
        self.task.succeeded.connect(lambda text: (self._done_task(), self.summary.setPlainText(text.strip()),
                                                  self.status.setText("Comentário da IA abaixo.")))
        self.task.failed.connect(lambda e: (self._done_task(), self.summary.setPlainText(f"Falha da IA: {e}")))
        self.task.start()

    def summary_source(self) -> str:
        r = self.report
        if r is None:
            return ""
        parts = []
        if r.app and r.app.available:
            parts.append("COMMITS NOVOS DO FÁBRICA:\n" + "\n".join(r.app.commits[:30]))
        risky = [d for d in r.deps if d.vulns or d.outdated]
        if risky:
            parts.append("DEPENDÊNCIAS DO PROJETO:\n" + "\n".join(
                f"- {d.name}: em uso {d.current}, última {d.latest}; falhas: "
                + ("; ".join(f"{v.id} {v.summary} (corrigida em {', '.join(v.fixed) or '?'})" for v in d.vulns) or "nenhuma")
                for d in risky))
        for s in r.repos:
            if s.new_tag or s.new_commits:
                parts.append(f"REPOSITÓRIO {s.repo.name}: versão {s.latest_tag} (vista: {s.repo.seen_tag or 'nenhuma'})\n"
                             + (s.release_notes[:3000] if s.release_notes else "(sem notas de versão)"))
        return "\n\n".join(parts)

    def summarize(self):
        source = self.summary_source()
        if not source:
            self.summary.setPlainText("Nada novo para resumir.")
            return
        prompt = ("Resuma em português, de forma objetiva, as novidades abaixo para um desenvolvedor. "
                  "Destaque primeiro falhas de segurança, depois mudanças que valem atualizar, e diga o que "
                  "pode esperar. Use no máximo 12 linhas.\n\n" + source)
        self._busy(True, "IA local resumindo…")
        self.summary.setPlainText("…")
        self.task = BackgroundTask(lambda: self.summarize_fn(prompt), self)
        self.task.succeeded.connect(lambda text: (self._done_task(), self.summary.setPlainText(text.strip()),
                                                  self.render()))
        self.task.failed.connect(lambda e: (self._done_task(), self.summary.setPlainText(f"Falha da IA: {e}"),
                                            self.render()))
        self.task.start()
