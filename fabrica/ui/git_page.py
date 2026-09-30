"""Página Git e GitHub (MainWindow herda desta classe)."""

from __future__ import annotations

import re
import time
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox,
    QPlainTextEdit, QSplitter, QVBoxLayout, QWidget,
)

from fabrica.core import gitops
from fabrica.core.workspace import projects_dir
from fabrica.ui import theme
from fabrica.ui.pages import _button, _item, _table
from fabrica.ui.widgets import Card

FILE_COLORS = {"novo": theme.GREEN, "apagado": theme.RED, "conflito": theme.RED, "alterado": theme.YELLOW}
RUN_COLORS = {"success": theme.GREEN, "failure": theme.RED, "cancelled": theme.MUTED}


class GitPage:
    def _init_git(self):
        self.git_state: gitops.Status | None = None
        self.git_commits: list[gitops.Commit] = []
        self.gh_login: str | None = None
        self._last_request = ""

    # ------------------------------------------------------------------ layout

    def _page_git(self) -> QWidget:
        page, lay = self._page_shell("Git e GitHub", "Cada versão do projeto fica guardada: volte a qualquer ponto, "
                                                     "trabalhe em branches e publique no GitHub.")
        top = QHBoxLayout()
        self.git_state_lbl = QLabel("Abra um projeto.")
        self.git_state_lbl.setTextFormat(Qt.RichText)
        self.git_state_lbl.setWordWrap(True)
        top.addWidget(self.git_state_lbl, 1)
        self.git_init_btn = _button("Iniciar Git neste projeto", self.git_init, "primary")
        self.git_init_btn.hide()
        top.addWidget(self.git_init_btn)
        top.addWidget(_button("⟳ Atualizar", self.refresh_git))
        lay.addLayout(top)

        split = QSplitter(Qt.Horizontal)
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        card = Card("ALTERAÇÕES AINDA SEM COMMIT", "✎")
        self.git_files = QListWidget()
        card.body.addWidget(self.git_files, 1)
        self.commit_msg = QLineEdit()
        self.commit_msg.setPlaceholderText("Mensagem do commit (em branco = gerada automaticamente)")
        self.commit_msg.returnPressed.connect(self.git_commit)
        card.body.addWidget(self.commit_msg)
        self.commit_btn = _button("✔ Commit", self.git_commit, "primary", "Guarda esta versão do projeto")
        card.body.addWidget(self.commit_btn)
        self.auto_commit_chk = QCheckBox("Commit automático a cada tarefa da IA")
        self.auto_commit_chk.setChecked(self.settings.git_auto_commit)
        self.auto_commit_chk.toggled.connect(self._auto_commit_changed)
        card.body.addWidget(self.auto_commit_chk)
        ll.addWidget(card, 3)

        card = Card("BRANCH", "⎇")
        r = QHBoxLayout()
        self.branch_combo = QComboBox()
        r.addWidget(self.branch_combo, 1)
        r.addWidget(_button("Trocar", self.git_switch))
        card.body.addLayout(r)
        r = QHBoxLayout()
        self.new_branch = QLineEdit()
        self.new_branch.setPlaceholderText("nova-funcionalidade")
        r.addWidget(self.new_branch, 1)
        r.addWidget(_button("+ Nova branch", self.git_new_branch))
        card.body.addLayout(r)
        ll.addWidget(card)

        card = Card("IDENTIDADE DOS COMMITS", "👤")
        r = QHBoxLayout()
        self.git_name = QLineEdit()
        self.git_name.setPlaceholderText("Seu nome")
        self.git_email = QLineEdit()
        self.git_email.setPlaceholderText("seu@email.com")
        r.addWidget(self.git_name)
        r.addWidget(self.git_email)
        r.addWidget(_button("Salvar", self.git_save_identity))
        card.body.addLayout(r)
        ll.addWidget(card)
        split.addWidget(left)

        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        card = Card("HISTÓRICO", "↺")
        self.commit_table = _table(["Commit", "Data", "Autor", "Mensagem"], 3)
        self.commit_table.itemSelectionChanged.connect(self._show_commit)
        card.body.addWidget(self.commit_table, 2)
        self.commit_view = QPlainTextEdit()
        self.commit_view.setObjectName("console")
        self.commit_view.setReadOnly(True)
        self.commit_view.setPlaceholderText("Selecione um commit para ver o que mudou.")
        card.body.addWidget(self.commit_view, 2)
        r = QHBoxLayout()
        r.addStretch()
        r.addWidget(_button("↶ Reverter este commit", self.git_revert, "danger",
                            "Cria um novo commit que desfaz o selecionado (o histórico é mantido)."))
        card.body.addLayout(r)
        rl.addWidget(card, 3)

        card = Card("GITHUB", "☁")
        self.gh_lbl = QLabel()
        self.gh_lbl.setWordWrap(True)
        self.gh_lbl.setTextFormat(Qt.RichText)
        self.gh_lbl.setOpenExternalLinks(True)
        card.body.addWidget(self.gh_lbl)
        r = QHBoxLayout()
        self.gh_token = QLineEdit()
        self.gh_token.setMinimumWidth(160)
        self.gh_token.setEchoMode(QLineEdit.Password)
        self.gh_token.setPlaceholderText("Token do GitHub (ghp_... ou github_pat_...)")
        r.addWidget(self.gh_token, 1)
        r.addWidget(_button("Salvar", self.gh_save_token, None, "Confere o token no GitHub e guarda no cofre do Windows"))
        r.addWidget(_button("Criar", lambda: QDesktopServices.openUrl(QUrl(gitops.TOKEN_URL)), None,
                            "Cria um token no GitHub, já com as permissões 'repo' e 'workflow' marcadas"))
        r.addWidget(_button("✖", self.gh_remove_token, None, "Remover o token salvo"))
        card.body.addLayout(r)
        for group in (
                (("☁ Publicar", self.gh_publish, "primary", "Cria o repositório no GitHub e envia o projeto"),
                 ("⇪ Enviar (push)", self.git_push, "outline", ""),
                 ("⇩ Atualizar (pull)", self.git_pull, None, "")),
                (("⇄ Pull request", self.gh_pull_request, None, "Propõe juntar a branch atual à principal"),
                 ("⤓ Clonar", self.gh_clone, None, "Baixa um repositório do GitHub como novo projeto"),
                 ("↗ Abrir", self.gh_open, None, "Abre o repositório no GitHub, no navegador"))):
            r = QHBoxLayout()
            for text, fn, name, tip in group:
                r.addWidget(_button(text, fn, name, tip))
            card.body.addLayout(r)
        r = QHBoxLayout()
        r.addWidget(QLabel("<b>Builds (GitHub Actions)</b>"))
        r.addStretch()
        r.addWidget(_button("⟳ Ver builds", self.gh_runs))
        card.body.addLayout(r)
        self.runs_table = _table(["Build", "Situação", "Branch", "Quando (UTC)", "Título"], 4)
        self.runs_table.itemDoubleClicked.connect(self._open_run)
        card.body.addWidget(self.runs_table, 1)
        rl.addWidget(card, 3)
        split.addWidget(right)
        split.setStretchFactor(0, 2)
        split.setStretchFactor(1, 3)
        lay.addWidget(split, 1)
        self._refresh_gh_label()
        return page

    # ------------------------------------------------------------------ helpers

    def _gh_token(self) -> str | None:
        return self.secrets.get(gitops.GITHUB_TOKEN)

    def _token_for_remote(self) -> str | None:
        """Só manda o token para o github.com; outros servidores usam o login do próprio Git."""
        remote = self.git_state.remote if self.git_state else ""
        return self._gh_token() if "github.com" in remote else None

    def _git_job(self, title: str, fn, after=None, reload_files: bool = False):
        if not self.project:
            QMessageBox.information(self, title, "Abra um projeto primeiro.")
            return
        self.git_state_lbl.setText(f"⏳ {title}…")

        def done(result):
            self.add_activity("ok", title)
            if reload_files:
                self.editor.reload_from_disk()
            if after:
                after(result)
            self.refresh_git()

        def failed(msg):
            self.refresh_git()
            self._fail(title, msg)

        self.bg.start(fn, on_done=done, on_error=failed)

    def _refresh_gh_label(self, extra: str = ""):
        if not hasattr(self, "gh_lbl"):
            return
        if self._gh_token():
            who = f"@{self.gh_login}" if self.gh_login else "token salvo"
            text = f"<span style='color:{theme.GREEN}'>●</span> Conectado ao GitHub ({who})."
        else:
            text = (f"<span style='color:{theme.YELLOW}'>●</span> Sem token: crie um em "
                    f"<a style='color:{theme.ACCENT}' href='{gitops.TOKEN_URL}'>github.com/settings/tokens</a> "
                    "(permissões <b>repo</b> e <b>workflow</b>), cole abaixo e salve. Ele fica no cofre do Windows. "
                    "Sem token, o envio ainda funciona pela janela de login do Git para Windows.")
        self.gh_lbl.setText(text + (f"<br>{extra}" if extra else ""))

    # ------------------------------------------------------------------ estado

    def refresh_git(self):
        if not hasattr(self, "git_state_lbl") or not self.project:
            return
        if not gitops.git_available():
            self.git_state = None
            self.git_state_lbl.setText(f"<span style='color:{theme.YELLOW}'>●</span> "
                                       + gitops.INSTALL_HINT.replace("\n", "<br>"))
            self.git_init_btn.hide()
            return
        root = self.project

        def collect():
            st = gitops.status(root)
            if not st.is_repo:
                return st, [], ("", []), ("", "")
            return st, gitops.log(root), gitops.branches(root), gitops.identity(root)

        def show(result):
            if self.project != root:
                return
            st, commits, (current, names), (name, email) = result
            self.git_state, self.git_commits = st, commits
            self.git_init_btn.setVisible(not st.is_repo)
            if not st.is_repo:
                self.git_state_lbl.setText("Este projeto ainda não usa Git. Clique em <b>Iniciar Git neste "
                                           "projeto</b> para guardar versões e poder publicar no GitHub.")
                self.git_files.clear()
                self.commit_table.setRowCount(0)
                return
            sync = ""
            if st.upstream:
                sync = f" • ↑ {st.ahead} para enviar • ↓ {st.behind} para receber"
            remote = st.remote or "sem repositório remoto"
            self.git_state_lbl.setText(
                f"<span style='color:{theme.GREEN}'>●</span> Branch <b>{st.branch}</b> • "
                f"{len(st.files)} alteração(ões) sem commit{sync} • {remote}")
            self.git_files.clear()
            for kind, path in st.files:
                it = QListWidgetItem(f"{kind:<9} {path}")
                it.setForeground(QColor(FILE_COLORS.get(kind, theme.TEXT)))
                self.git_files.addItem(it)
            if not st.files:
                self.git_files.addItem("Nada pendente: tudo guardado no Git.")
            self.commit_msg.setPlaceholderText(gitops.suggest_message(st.files) or "Mensagem do commit")
            self.branch_combo.clear()
            self.branch_combo.addItems(names)
            self.branch_combo.setCurrentText(current)
            if not self.git_name.hasFocus():
                self.git_name.setText(name)
                self.git_email.setText(email)
            t = self.commit_table
            t.setRowCount(0)
            for c in commits:
                row = t.rowCount()
                t.insertRow(row)
                t.setItem(row, 0, _item(c.short, theme.ACCENT, c))
                t.setItem(row, 1, _item(c.date))
                t.setItem(row, 2, _item(c.author))
                t.setItem(row, 3, _item(c.subject))
            for col in range(3):
                t.resizeColumnToContents(col)

        self.bg.start(collect, on_done=show, on_error=lambda m: self.git_state_lbl.setText(f"Git: {m}"))

    def _auto_commit_changed(self, on: bool):
        self.settings.git_auto_commit = on
        self.store.save(self.settings)

    # ------------------------------------------------------------------ ações locais

    def git_init(self):
        token = self._gh_token()
        root = self.project

        def work():
            gitops.init_repo(root)
            name, email = gitops.identity(root)
            if (not name or not email) and token:
                gh = gitops.GitHub(token)
                user = gh.user()
                gitops.set_identity(root, user.get("name") or user["login"], gh.commit_email())
            gitops.commit(root, "Versão inicial (Fábrica App)")

        self._git_job("Git iniciado no projeto", work)

    def git_commit(self):
        st = self.git_state
        if not st or not st.is_repo:
            QMessageBox.information(self, "Commit", "Inicie o Git neste projeto primeiro.")
            return
        msg = self.commit_msg.text().strip() or gitops.suggest_message(st.files)
        root = self.project

        def after(h):
            self.commit_msg.clear()
            if not h:
                QMessageBox.information(self, "Commit", "Não há alterações para guardar.")

        self._git_job("Commit feito", lambda: gitops.commit(root, msg), after)

    def git_after_task(self, result):
        """Commit automático só dos arquivos que o agente alterou nesta tarefa."""
        root = self.project
        if not (root and result.changed_files and self.settings.git_auto_commit and (root / ".git").exists()
                and gitops.git_available()):
            return
        first = (self._last_request.strip().splitlines() or ["tarefa"])[0][:60]
        msg = f"Fábrica: {first}"
        files = list(result.changed_files)

        def done(h):
            if h:
                self._system(f"Commit automático {h}: {msg}")
                self.refresh_git()

        self.bg.start(lambda: gitops.commit(root, msg, files), on_done=done,
                      on_error=lambda m: self._system(f"Commit automático não foi feito: {m}"))

    def _selected_commit(self) -> gitops.Commit | None:
        row = self.commit_table.currentRow()
        item = self.commit_table.item(row, 0) if row >= 0 else None
        return item.data(Qt.UserRole) if item else None

    def _show_commit(self):
        c = self._selected_commit()
        if not c or not self.project:
            return
        root = self.project
        self.bg.start(lambda: gitops.show(root, c.hash), on_done=self.commit_view.setPlainText,
                      on_error=self.commit_view.setPlainText)

    def git_revert(self):
        c = self._selected_commit()
        if not c:
            QMessageBox.information(self, "Reverter", "Selecione um commit no histórico.")
            return
        if QMessageBox.question(self, "Reverter", f"Desfazer as mudanças do commit {c.short} — “{c.subject}”?\n\n"
                                "Um novo commit será criado; nada do histórico é apagado.") != QMessageBox.Yes:
            return
        root = self.project
        self._git_job(f"Commit {c.short} revertido", lambda: gitops.revert(root, c.hash), reload_files=True)

    def git_switch(self):
        name = self.branch_combo.currentText()
        if not name or (self.git_state and name == self.git_state.branch):
            return
        root = self.project
        self._git_job(f"Branch trocada para {name}", lambda: gitops.switch_branch(root, name), reload_files=True)

    def git_new_branch(self):
        name = self.new_branch.text().strip()
        if not gitops.valid_branch(name):
            QMessageBox.warning(self, "Nova branch", "Use letras, números, '-', '_' ou '/', sem espaços.")
            return
        root = self.project
        self._git_job(f"Branch {name} criada", lambda: gitops.create_branch(root, name),
                      lambda _: self.new_branch.clear())

    def git_save_identity(self):
        name, email = self.git_name.text().strip(), self.git_email.text().strip()
        if not name or "@" not in email:
            QMessageBox.warning(self, "Identidade", "Informe nome e um e-mail válido.")
            return
        root = self.project
        self._git_job("Identidade salva", lambda: gitops.set_identity(root, name, email))

    # ------------------------------------------------------------------ GitHub

    def gh_save_token(self):
        token = self.gh_token.text().strip()
        if not token or any(c.isspace() for c in token):
            QMessageBox.warning(self, "GitHub", "Cole só o token, sem espaços.")
            return

        def ok(user):
            self.secrets.set(gitops.GITHUB_TOKEN, token)
            self.gh_token.clear()
            self.gh_login = user.get("login")
            self._refresh_gh_label()
            self.add_activity("ok", f"GitHub conectado: @{self.gh_login}")

        self.bg.start(lambda: gitops.GitHub(token).user(), on_done=ok,
                      on_error=lambda m: self._fail("GitHub", m))

    def gh_remove_token(self):
        self.secrets.delete(gitops.GITHUB_TOKEN)
        self.gh_login = None
        self._refresh_gh_label()

    def _need_token(self) -> str | None:
        token = self._gh_token()
        if not token:
            QMessageBox.information(self, "GitHub", "Salve um token do GitHub primeiro (botão Criar token).")
        return token

    def _slug(self) -> tuple[str, str] | None:
        slug = gitops.github_slug(self.git_state.remote if self.git_state else "")
        if not slug:
            QMessageBox.information(self, "GitHub", "Este projeto ainda não está no GitHub. "
                                                    "Clique em ☁ Publicar no GitHub.")
        return slug

    def gh_publish(self):
        token = self._need_token()
        if not token or not self.project:
            return
        if self.git_state and self.git_state.remote:
            QMessageBox.information(self, "Publicar", f"Este projeto já tem repositório remoto:\n"
                                                      f"{self.git_state.remote}\n\nUse ⇪ Enviar.")
            return
        default = re.sub(r"[^A-Za-z0-9._-]+", "-", self.project.name).strip("-") or "meu-projeto"
        name, ok = QInputDialog.getText(self, "Publicar no GitHub", "Nome do repositório:", text=default)
        if not ok or not name.strip():
            return
        private = QMessageBox.question(self, "Publicar no GitHub", "Repositório privado (só você vê)?\n\n"
                                       "Sim = privado   •   Não = público") == QMessageBox.Yes
        root = self.project

        def work():
            gh = gitops.GitHub(token)
            if not gitops.is_repo(root):
                gitops.init_repo(root)
            name_, email = gitops.identity(root)
            if not name_ or not email:
                user = gh.user()
                gitops.set_identity(root, user.get("name") or user["login"], gh.commit_email())
            gitops.commit(root, "Versão inicial (Fábrica App)")
            repo = gh.create_repo(name.strip(), private)
            gitops.set_remote(root, repo["clone_url"])
            gitops.push(root, token)
            return repo["html_url"]

        self._git_job("Projeto publicado no GitHub", work,
                      lambda url: (self._refresh_gh_label(f"Publicado em <a style='color:{theme.ACCENT}' "
                                                          f"href='{url}'>{url}</a>"),
                                   QDesktopServices.openUrl(QUrl(url))))

    def git_push(self):
        root = self.project
        token = self._token_for_remote()
        self._git_job("Enviado ao repositório remoto", lambda: gitops.push(root, token))

    def git_pull(self):
        root = self.project
        token = self._token_for_remote()
        self._git_job("Atualizado do repositório remoto", lambda: gitops.pull(root, token), reload_files=True)

    def gh_pull_request(self):
        token = self._need_token()
        slug = token and self._slug()
        if not slug:
            return
        head = self.git_state.branch
        title = self.git_commits[0].subject if self.git_commits else head
        root = self.project

        def work():
            gh = gitops.GitHub(token)
            base = gh.default_branch(*slug)
            if base == head:
                raise gitops.GitError(f"Você está na branch principal ({base}). Crie uma branch nova, faça os "
                                      "commits nela e depois abra o pull request.")
            gitops.push(root, token)
            return gh.create_pr(*slug, head=head, base=base, title=title,
                                body="Aberto pelo Fábrica App.")

        self._git_job("Pull request aberto", work, lambda url: QDesktopServices.openUrl(QUrl(url)))

    def gh_clone(self):
        token = self._gh_token()
        if not token:
            self._ask_clone([], None)
            return
        # a lista dos seus repositórios vem em segundo plano, para a janela não travar
        self.bg.start(lambda: [r["clone_url"] for r in gitops.GitHub(token).repos()],
                      on_done=lambda urls: self._ask_clone(urls, token),
                      on_error=lambda _m: self._ask_clone([], token))

    def _ask_clone(self, options: list[str], token: str | None):
        url, ok = QInputDialog.getItem(self, "Clonar repositório", "Escolha um dos seus repositórios ou cole o "
                                       "endereço (https://github.com/dono/projeto):", options, 0, True)
        url = url.strip()
        if not ok or not url:
            return
        dest = projects_dir() / gitops.repo_name_from_url(url)
        if dest.exists():
            dest = dest.with_name(f"{dest.name}-{time.strftime('%Y%m%d-%H%M%S')}")
        self.git_state_lbl.setText(f"⏳ Clonando {url}…")
        self.bg.start(lambda: gitops.clone(url, dest, token), on_done=lambda p: (
            self.add_activity("ok", f"Repositório clonado: {Path(p).name}"), self.open_project(Path(p))),
            on_error=lambda m: self._fail("Clonar", m))

    def gh_open(self):
        slug = self._slug()
        if slug:
            QDesktopServices.openUrl(QUrl(f"https://github.com/{slug[0]}/{slug[1]}"))

    def gh_runs(self):
        token = self._need_token()
        slug = token and self._slug()
        if not slug:
            return

        def show(runs):
            t = self.runs_table
            t.setRowCount(0)
            for run in runs:
                row = t.rowCount()
                t.insertRow(row)
                state = run.conclusion or run.status
                label = {"success": "✔ passou", "failure": "✖ falhou", "cancelled": "cancelado",
                         "in_progress": "◐ rodando", "queued": "na fila"}.get(state, state)
                t.setItem(row, 0, _item(run.name, None, run))
                t.setItem(row, 1, _item(label, RUN_COLORS.get(run.conclusion, theme.ACCENT)))
                t.setItem(row, 2, _item(run.branch))
                t.setItem(row, 3, _item(run.created))
                t.setItem(row, 4, _item(run.title))
            for col in range(4):
                t.resizeColumnToContents(col)
            if not runs:
                self._refresh_gh_label("Nenhum build no GitHub Actions ainda.")

        self.bg.start(lambda: gitops.GitHub(token).runs(*slug), on_done=show,
                      on_error=lambda m: self._fail("Builds", m))

    def _open_run(self, item):
        run = self.runs_table.item(item.row(), 0).data(Qt.UserRole)
        if run:
            QDesktopServices.openUrl(QUrl(run.url))
