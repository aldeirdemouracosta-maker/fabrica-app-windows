
from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QPlainTextEdit,
    QStackedWidget, QWidget, QComboBox, QMessageBox
)

from app.system.diagnostics import SystemDiagnostics
from app.system.backend_advisor import recommend_backend


class FirstRunDialog(QDialog):
    def __init__(self, profile_manager, router, onboarding_state, parent=None):
        super().__init__(parent)
        self.pm = profile_manager
        self.router = router
        self.onboarding_state = onboarding_state
        self.report = None
        self.recommendation = None

        self.setWindowTitle("FÁBRICA - APP — Primeira Inicialização")
        self.resize(760, 560)

        outer = QVBoxLayout(self)

        title = QLabel("CONFIGURAÇÃO INICIAL")
        title.setStyleSheet("font-size:20pt;font-weight:800;color:#38d6ff;")
        outer.addWidget(title)

        self.stack = QStackedWidget()
        outer.addWidget(self.stack, 1)

        self.stack.addWidget(self._page_welcome())
        self.stack.addWidget(self._page_scan())
        self.stack.addWidget(self._page_backend())
        self.stack.addWidget(self._page_finish())

        nav = QHBoxLayout()
        self.prev_btn = QPushButton("Voltar")
        self.prev_btn.clicked.connect(self.prev_page)
        self.next_btn = QPushButton("Avançar")
        self.next_btn.clicked.connect(self.next_page)
        nav.addWidget(self.prev_btn)
        nav.addStretch()
        nav.addWidget(self.next_btn)
        outer.addLayout(nav)

        self._sync_nav()

    def _page_welcome(self):
        w = QWidget()
        l = QVBoxLayout(w)
        l.addWidget(QLabel(
            "O Fábrica é um agente de programação que usa IA local.\n\n"
            "Recomendado: llama.cpp (llama-server, build Vulkan), por exemplo:\n"
            "  llama-server -m modelo.gguf -ngl 99 -c 16384 --jinja --port 8080\n\n"
            "Também funcionam KoboldCpp, Jan, llamafile, LocalAI, LM Studio e Ollama. "
            "Nesta configuração vamos detectar hardware, Vulkan e servidores locais. "
            "Nenhuma chave de API é obrigatória."
        ))
        l.addStretch()
        return w

    def _page_scan(self):
        w = QWidget()
        l = QVBoxLayout(w)
        self.scan_output = QPlainTextEdit()
        self.scan_output.setReadOnly(True)
        self.scan_btn = QPushButton("Executar diagnóstico")
        self.scan_btn.clicked.connect(self.run_scan)
        l.addWidget(self.scan_btn)
        l.addWidget(self.scan_output, 1)
        return w

    def _page_backend(self):
        w = QWidget()
        l = QVBoxLayout(w)
        self.backend_summary = QLabel("Execute o diagnóstico primeiro.")
        self.backend_summary.setWordWrap(True)
        l.addWidget(self.backend_summary)

        self.profile_combo = QComboBox()
        l.addWidget(QLabel("Perfil inicial de IA:"))
        l.addWidget(self.profile_combo)

        test = QPushButton("Testar perfil selecionado")
        test.clicked.connect(self.test_selected_profile)
        l.addWidget(test)
        l.addStretch()
        return w

    def _page_finish(self):
        w = QWidget()
        l = QVBoxLayout(w)
        self.finish_label = QLabel(
            "Configuração inicial pronta.\n\n"
            "Você poderá alterar IA, modelos e APIs a qualquer momento.\nUse 'Hardware IA' para analisar modelos locais e aplicar recomendações por tarefa."
        )
        self.finish_label.setWordWrap(True)
        l.addWidget(self.finish_label)
        l.addStretch()
        return w

    def run_scan(self):
        self.scan_btn.setEnabled(False)
        self.scan_output.setPlainText("Diagnosticando sistema...")
        try:
            self.report = SystemDiagnostics().collect()
            self.recommendation = recommend_backend(self.report)

            lines = [
                f"SO: {self.report.os_name} {self.report.os_version}",
                f"Arquitetura: {self.report.architecture}",
                f"CPU: {self.report.cpu}",
                f"Threads lógicas: {self.report.logical_cpus}",
                f"RAM: {self.report.ram_gb} GB",
                f"Python: {self.report.python}",
                f"Vulkan: {'SIM' if self.report.vulkan_available else 'NÃO'}",
                "",
                "GPUs:",
            ]
            if self.report.gpus:
                for g in self.report.gpus:
                    mem = f" • {g['memory_mb']} MB" if g.get("memory_mb") else ""
                    lines.append(f"- {g['name']} • {g['vendor']}{mem}")
            else:
                lines.append("- nenhuma GPU detectada pelo diagnóstico atual")

            lines += ["", "Runtimes:"]
            for r in self.report.runtimes:
                status = "OK" if r["found"] else "não encontrado"
                extra = f" • {r['version']}" if r.get("version") else ""
                lines.append(f"- {r['name']}: {status}{extra}")

            lines += [
                "",
                "Recomendação:",
                f"- Provider: {self.recommendation.provider}",
                f"- Endpoint: {self.recommendation.endpoint}",
                f"- Motivo: {self.recommendation.reason}",
            ]

            self.scan_output.setPlainText("\n".join(lines))
            self._populate_profiles()
        finally:
            self.scan_btn.setEnabled(True)

    def _populate_profiles(self):
        self.profile_combo.clear()
        profiles = self.pm.list_profiles()
        selected = None

        for i, p in enumerate(profiles):
            self.profile_combo.addItem(
                f"{p.name} — {p.base_url} — {p.model}",
                p.id
            )
            if selected is None and self.recommendation and p.provider == self.recommendation.provider:
                if p.base_url.rstrip("/") == self.recommendation.endpoint.rstrip("/"):
                    selected = i

        if profiles:
            self.profile_combo.setCurrentIndex(selected or 0)

        if self.recommendation:
            self.backend_summary.setText(
                f"Recomendação: {self.recommendation.provider}\n"
                f"{self.recommendation.endpoint}\n\n"
                f"{self.recommendation.reason}"
            )

    def test_selected_profile(self):
        profile_id = self.profile_combo.currentData()
        if not profile_id:
            return
        profile = self.router.profile_by_id(profile_id)
        ok = self.router._health_profile(profile)
        QMessageBox.information(
            self,
            "Teste de IA",
            "Conexão OK." if ok else "Perfil selecionado está offline ou ainda não foi configurado."
        )

    def prev_page(self):
        i = self.stack.currentIndex()
        if i > 0:
            self.stack.setCurrentIndex(i - 1)
        self._sync_nav()

    def next_page(self):
        i = self.stack.currentIndex()

        if i == 1 and self.report is None:
            self.run_scan()

        if i == 2:
            profile_id = self.profile_combo.currentData()
            if profile_id:
                self.pm.set_active(profile_id)

        if i >= self.stack.count() - 1:
            self.onboarding_state.mark_completed()
            self.accept()
            return

        self.stack.setCurrentIndex(i + 1)
        self._sync_nav()

    def _sync_nav(self):
        i = self.stack.currentIndex()
        self.prev_btn.setEnabled(i > 0)
        self.next_btn.setText("Concluir" if i == self.stack.count() - 1 else "Avançar")
