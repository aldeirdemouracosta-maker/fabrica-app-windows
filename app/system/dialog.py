
from __future__ import annotations

from PySide6.QtWidgets import QDialog, QVBoxLayout, QPushButton, QPlainTextEdit, QLabel

from app.system.diagnostics import SystemDiagnostics
from app.system.backend_advisor import recommend_backend


class SystemDiagnosticsDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Diagnóstico do Sistema")
        self.resize(760, 560)

        outer = QVBoxLayout(self)
        outer.addWidget(QLabel("Hardware, runtimes e backend local"))

        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        outer.addWidget(self.output, 1)

        btn = QPushButton("Atualizar diagnóstico")
        btn.clicked.connect(self.refresh)
        outer.addWidget(btn)

        self.refresh()

    def refresh(self):
        r = SystemDiagnostics().collect()
        rec = recommend_backend(r)

        lines = [
            f"SO: {r.os_name}",
            f"Versão: {r.os_version}",
            f"Arquitetura: {r.architecture}",
            f"CPU: {r.cpu}",
            f"Threads: {r.logical_cpus}",
            f"RAM: {r.ram_gb} GB",
            f"Vulkan: {'SIM' if r.vulkan_available else 'NÃO'}",
            "",
            "GPUs:",
        ]

        if r.gpus:
            for g in r.gpus:
                lines.append(
                    f"- {g['name']} | {g['vendor']} | "
                    f"{g.get('memory_mb') or '?'} MB"
                )
        else:
            lines.append("- nenhuma detectada")

        lines += ["", "Runtimes:"]
        for x in r.runtimes:
            lines.append(
                f"- {x['name']}: {'OK' if x['found'] else 'NÃO'}"
                + (f" | {x['version']}" if x.get("version") else "")
            )

        lines += [
            "",
            "Backend recomendado:",
            f"- {rec.provider}",
            f"- {rec.endpoint}",
            f"- confiança: {rec.confidence}",
            f"- {rec.reason}",
        ]

        self.output.setPlainText("\n".join(lines))
