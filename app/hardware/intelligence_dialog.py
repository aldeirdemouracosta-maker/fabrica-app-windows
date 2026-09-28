
from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QPushButton, QPlainTextEdit,
    QLabel, QMessageBox
)

from app.system.diagnostics import SystemDiagnostics
from app.hardware.benchmark import LightweightBenchmark
from app.hardware.model_advisor import ModelAdvisor, ModelCandidate
from app.ai.inventory import ModelInventory
from app.ai.task_router import TaskRoute


class HardwareIntelligenceDialog(QDialog):
    def __init__(self, router, task_routing_manager, parent=None):
        super().__init__(parent)
        self.router = router
        self.rm = task_routing_manager
        self.inventory = ModelInventory(router)
        self.recommendations = []

        self.setWindowTitle("Hardware Intelligence")
        self.resize(860, 620)

        outer = QVBoxLayout(self)
        outer.addWidget(QLabel(
            "Analisa hardware, modelos locais instalados e sugere roteamento por tarefa."
        ))

        buttons = QHBoxLayout()
        scan = QPushButton("Analisar")
        scan.clicked.connect(self.analyze)
        benchmark = QPushButton("Benchmark leve")
        benchmark.clicked.connect(self.run_benchmark)
        apply_btn = QPushButton("Aplicar recomendações")
        apply_btn.clicked.connect(self.apply_recommendations)
        buttons.addWidget(scan)
        buttons.addWidget(benchmark)
        buttons.addWidget(apply_btn)
        outer.addLayout(buttons)

        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        outer.addWidget(self.output, 1)

        self.analyze()

    def _vram_gb(self, report):
        vals = []
        for g in report.gpus:
            mb = g.get("memory_mb")
            if mb:
                vals.append(float(mb) / 1024.0)
        return max(vals) if vals else None

    def analyze(self):
        report = SystemDiagnostics().collect()
        vram = self._vram_gb(report)

        try:
            items = self.inventory.ollama_models()
        except Exception:
            items = []

        candidates = [
            ModelCandidate(x.name, x.size_bytes, x.provider)
            for x in items
        ]
        advisor = ModelAdvisor(report.ram_gb, vram)

        lines = [
            "=== HARDWARE ===",
            f"RAM: {report.ram_gb} GB",
            f"VRAM detectada: {round(vram,1) if vram else 'não informada'} GB",
            f"Vulkan: {'SIM' if report.vulkan_available else 'NÃO'}",
            "",
            "=== MODELOS OLLAMA INSTALADOS ===",
        ]

        if not candidates:
            lines.append("Nenhum modelo Ollama encontrado ou Ollama offline.")
            self.recommendations = []
            self.output.setPlainText("\n".join(lines))
            return

        for m in candidates:
            a = advisor.assess(m)
            size = f"{a.size_gb:.2f} GB" if a.size_gb is not None else "tamanho desconhecido"
            lines.append(f"- {m.name}: {size} • {a.fit}")
            lines.append(f"  {a.reason}")

        self.recommendations = advisor.recommend_for_tasks(candidates)

        lines += ["", "=== RECOMENDAÇÕES POR TAREFA ==="]
        for r in self.recommendations:
            lines.append(
                f"- {r.task}: {r.model or 'nenhum'} "
                f"({r.confidence})"
            )
            lines.append(f"  {r.reason}")

        self.output.setPlainText("\n".join(lines))

    def run_benchmark(self):
        result = LightweightBenchmark().run()
        self.output.appendPlainText(
            "\n\n=== BENCHMARK LEVE ===\n"
            f"CPU/hash: {result.cpu_hash_mb_s} MB/s\n"
            f"Memória/cópia: {result.memory_copy_mb_s} MB/s\n"
            f"Duração: {result.duration_s}s\n\n"
            "Observação: este teste mede CPU/memória, não tokens por segundo da IA."
        )

    def apply_recommendations(self):
        if not self.recommendations:
            QMessageBox.information(
                self, "Hardware Intelligence",
                "Não há recomendações locais para aplicar."
            )
            return

        # Descobre o perfil Ollama.
        ollama_profile = None
        for p in self.router.profile_manager.list_profiles():
            if p.provider == "ollama":
                ollama_profile = p
                break

        if ollama_profile is None:
            QMessageBox.warning(self, "Hardware Intelligence", "Perfil Ollama não encontrado.")
            return

        for rec in self.recommendations:
            if rec.model:
                self.rm.set(TaskRoute(
                    task=rec.task,
                    profile_id=ollama_profile.id,
                    model=rec.model,
                ))

        QMessageBox.information(
            self,
            "Hardware Intelligence",
            "Roteamento local atualizado com as recomendações."
        )
