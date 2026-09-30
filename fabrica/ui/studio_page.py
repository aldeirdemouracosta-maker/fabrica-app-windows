"""
Estúdio de mockups e interface (MainWindow herda desta classe).

- guarda os mockups do projeto em mockups/ (imagens e HTML navegável);
- a IA gera um mockup HTML a partir de uma descrição ou de uma imagem de referência;
- implementa o mockup escolhido no próprio projeto, compara com o app atual e revisa
  usabilidade/acessibilidade (a imagem vai junto quando o modelo enxerga imagens).
"""

from __future__ import annotations

import base64
import html
import re
import shutil
import time
import unicodedata
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QImage, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMessageBox,
    QPlainTextEdit, QScrollArea, QSplitter, QVBoxLayout, QWidget,
)

from fabrica.ui import theme
from fabrica.ui.pages import _button
from fabrica.ui.widgets import Card

MOCKUP_DIRS = ("mockups", "design")
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}
MOCKUP_EXT = IMAGE_EXT | {".html", ".htm", ".svg"}
MAX_SIDE = 1568            # tamanho que os modelos com visão aproveitam sem desperdiçar tokens
MAX_BYTES = 3_500_000

SCREENS = {
    "Livre (só a descrição)": "",
    "Tela de login": "tela de login com e-mail/senha, 'lembrar de mim', 'esqueci a senha' e entrar com Google",
    "Painel (dashboard)": "painel com menu lateral, cartões de indicadores, gráfico, tabela de itens recentes",
    "Formulário de cadastro": "formulário de cadastro com validação visível, campos agrupados e botão salvar",
    "Lista com busca e filtros": "lista/tabela com busca, filtros, paginação e ações por linha",
    "Página inicial (landing)": "página inicial com chamada principal, benefícios, depoimentos e preços",
    "Configurações": "tela de configurações com abas, interruptores e botão salvar",
    "App de celular": "telas de aplicativo de celular (390x844) com barra inferior de navegação",
}
STYLES = {
    "Escuro neon (como o Fábrica)": "fundo azul-escuro #06111b, painéis #0a1a28, destaque ciano #22b8ff e verde "
                                    "#16e0a0, cantos arredondados, brilho sutil",
    "Claro minimalista": "fundo branco, muito espaço, tipografia forte, um único tom de destaque",
    "Corporativo": "sóbrio, azul-marinho e cinza, densidade média, foco em tabelas e formulários",
    "Fluent (Windows 11)": "estilo Fluent do Windows 11: Mica, cantos 8px, Segoe UI, destaque azul #0067c0",
    "Material Design": "Material Design 3: cores tonais, elevação suave, botões arredondados",
    "Colorido e moderno": "gradientes vivos, ilustrações simples, cartões com sombra, bem amigável",
}
TARGETS = {"Mockup HTML (abre no navegador)": "html", "Implementar direto no projeto": "impl"}


def list_mockups(root: Path) -> list[str]:
    root = Path(root)
    found = []
    for d in MOCKUP_DIRS:
        base = root / d
        if base.is_dir():
            found += [p for p in base.rglob("*") if p.is_file() and p.suffix.lower() in MOCKUP_EXT]
    found.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return [p.relative_to(root).as_posix() for p in found]


def slugify(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", plain.lower()).strip("-")
    return slug[:40] or "tela"


def image_for_ai(path: Path) -> dict:
    """Carrega, reduz se for grande e codifica a imagem para mandar ao modelo."""
    img = QImage(str(path))
    if img.isNull():
        raise ValueError(f"Não consegui abrir a imagem {Path(path).name}.")
    if max(img.width(), img.height()) > MAX_SIDE:
        img = img.scaled(MAX_SIDE, MAX_SIDE, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    for fmt, media, quality in (("PNG", "image/png", -1), ("JPEG", "image/jpeg", 85), ("JPEG", "image/jpeg", 60)):
        data = QByteArray()
        buf = QBuffer(data)
        buf.open(QIODevice.WriteOnly)
        img.save(buf, fmt, quality)
        buf.close()
        if data.size() <= MAX_BYTES:
            break
    return {"media_type": media, "data": base64.b64encode(bytes(data)).decode(), "name": Path(path).name}


def mockup_prompt(desc: str, screen: str, style: str, target: str, stack: str, ref: str | None,
                  ref_is_image: bool, out_path: str) -> str:
    what = "; ".join(x for x in (SCREENS.get(screen, ""), desc.strip()) if x) or "uma tela para este projeto"
    look = STYLES.get(style, style)
    ref_txt = ""
    if ref and ref_is_image:
        ref_txt = (" Use a imagem anexada como referência: reproduza o layout, a hierarquia, os espaçamentos e "
                   "as cores dela, ajustando só o que o pedido mudar.")
    elif ref:
        ref_txt = f" Use {ref} como ponto de partida e evolua conforme o pedido."
    if target == "impl":
        return (f"Implemente no projeto ({stack}) esta interface: {what}. Estilo visual: {look}.{ref_txt} "
                "Use a tecnologia de interface que o projeto já usa e siga a arquitetura existente; não remova "
                "funcionalidades. Textos em português do Brasil. Rode o build e os testes e resuma o que mudou.")
    return (f"Crie um mockup de interface: {what}. Estilo visual: {look}.{ref_txt} "
            f"Grave tudo em um único arquivo {out_path}, com CSS e JavaScript embutidos, sem bibliotecas nem "
            "arquivos externos (precisa abrir sem internet). Textos em português do Brasil, dados de exemplo "
            "realistas, layout responsivo (celular e computador), menus e abas clicáveis simulando a navegação, "
            "estados de foco/hover e contraste acessível. Não altere outros arquivos. No fim, diga o caminho do "
            "arquivo e resuma as decisões de design.")


class StudioPage:
    def _init_studio(self):
        self.attached_images: list[dict] = []

    def _page_studio(self) -> QWidget:
        page, lay = self._page_shell("Mockups e UI", "Crie, importe e evolua mockups com a IA e transforme-os em "
                                                     "interface de verdade no projeto.")
        split = QSplitter(Qt.Horizontal)
        left = QSplitter(Qt.Vertical)

        card = Card("MOCKUPS DO PROJETO", "▦")
        self.mockup_list = QListWidget()
        self.mockup_list.currentItemChanged.connect(self._preview_mockup)
        self.mockup_list.itemDoubleClicked.connect(lambda _: self.open_mockup())
        card.body.addWidget(self.mockup_list, 1)
        r = QHBoxLayout()
        r.addWidget(_button("📥 Importar", self.import_mockup, "outline",
                            "Copia um PNG/JPG (print, foto de rascunho, tela de outro app) para mockups/"))
        r.addWidget(_button("↗ Abrir", self.open_mockup))
        r.addWidget(_button("⟳", self.refresh_mockups, None, "Atualizar lista"))
        card.body.addLayout(r)
        card.body.addWidget(QLabel("<span style='color:#7fa6bb'>Ficam na pasta mockups/ do projeto.</span>",
                                   wordWrap=True))
        left.addWidget(card)

        card = Card("PRÉ-VISUALIZAÇÃO", "👁")
        self.mockup_preview = QLabel("Selecione um mockup.")
        self.mockup_preview.setAlignment(Qt.AlignCenter)
        self.mockup_preview.setWordWrap(True)
        self.mockup_preview.setTextFormat(Qt.RichText)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.mockup_preview)
        card.body.addWidget(scroll, 1)
        left.addWidget(card)
        left.setStretchFactor(0, 1)
        left.setStretchFactor(1, 2)
        split.addWidget(left)

        card = Card("CRIAR / EVOLUIR COM A IA", "✦")
        self.studio_desc = QPlainTextEdit()
        self.studio_desc.setPlaceholderText("Descreva a tela ou o ajuste. Ex.: “tela de pedidos de uma padaria, "
                                            "com busca por cliente e status colorido” ou “deixe o menu mais "
                                            "compacto e aumente o contraste”.")
        card.body.addWidget(self.studio_desc, 1)
        self.screen_combo = QComboBox()
        self.screen_combo.addItems(list(SCREENS))
        self.style_combo = QComboBox()
        self.style_combo.addItems(list(STYLES))
        self.target_combo = QComboBox()
        self.target_combo.addItems(list(TARGETS))
        for label, combo in (("Tipo de tela", self.screen_combo), ("Estilo", self.style_combo),
                             ("Resultado", self.target_combo)):
            r = QHBoxLayout()
            lbl = QLabel(label)
            lbl.setFixedWidth(90)
            r.addWidget(lbl)
            r.addWidget(combo, 1)
            card.body.addLayout(r)
        self.use_ref_chk = QCheckBox("Usar o mockup selecionado como referência")
        self.use_ref_chk.setChecked(True)
        card.body.addWidget(self.use_ref_chk)
        card.body.addWidget(_button("✦ Gerar", self.generate_mockup, "primary"))
        card.body.addWidget(_button("✦ Implementar o selecionado no projeto", self.implement_mockup, "outline"))
        r = QHBoxLayout()
        r.addWidget(_button("Comparar com o app", self.compare_mockup, None,
                            "A IA aponta as diferenças entre o mockup e a interface atual (sem alterar nada)"))
        r.addWidget(_button("Usabilidade", self.review_mockup, None,
                            "Revisão de usabilidade e acessibilidade (sem alterar nada)"))
        card.body.addLayout(r)
        card.body.addWidget(_button("🧩 Buscar kits de interface prontos", self._search_ui_kits, None,
                                    "Procura bibliotecas de componentes em GitHub, GitLab, Codeberg..."))
        hint = QLabel("<span style='color:#7fa6bb'>Para a IA <b>enxergar</b> imagens use um modelo com visão: "
                      "Claude, Gemini, ou local gemma3/gemma4, qwen2.5vl, llava. Com modelos só de texto "
                      "(ex.: qwen2.5-coder) use descrição ou mockups HTML.</span>")
        hint.setWordWrap(True)
        card.body.addWidget(hint)
        split.addWidget(card)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        lay.addWidget(split, 1)
        return page

    # ------------------------------------------------------------------ lista

    def refresh_mockups(self):
        if not hasattr(self, "mockup_list"):
            return
        current = self._selected_mockup()
        self.mockup_list.clear()
        if not self.project:
            return
        for rel in list_mockups(self.project):
            icon = "🖼" if Path(rel).suffix.lower() in IMAGE_EXT else "🌐"
            item = QListWidgetItem(f"{icon}  {rel}")
            item.setData(Qt.UserRole, rel)
            self.mockup_list.addItem(item)
            if rel == current:
                self.mockup_list.setCurrentItem(item)
        if not self.mockup_list.count():
            self.mockup_list.addItem("Nenhum mockup ainda. Importe uma imagem ou gere com a IA.")
            self.mockup_preview.setText("Selecione um mockup.")

    def _selected_mockup(self) -> str | None:
        item = self.mockup_list.currentItem() if hasattr(self, "mockup_list") else None
        return item.data(Qt.UserRole) if item else None

    def _preview_mockup(self, *_):
        rel = self._selected_mockup()
        if not rel or not self.project:
            return
        path = self.project / rel
        if path.suffix.lower() in IMAGE_EXT:
            pix = QPixmap(str(path))
            if not pix.isNull():
                width = max(300, self.mockup_preview.parentWidget().width() - 20)
                self.mockup_preview.setPixmap(pix.scaledToWidth(min(width, pix.width()), Qt.SmoothTransformation))
                return
        size = path.stat().st_size // 1024 if path.exists() else 0
        self.mockup_preview.setText(
            f"<p style='font-size:13pt'>🌐 <b>{html.escape(path.name)}</b></p>"
            f"<p>Mockup navegável ({size} KB). Clique em <b>↗ Abrir</b> para ver e clicar no navegador.</p>")

    def import_mockup(self):
        if not self.project:
            QMessageBox.information(self, "Mockups", "Abra um projeto primeiro.")
            return
        files, _ = QFileDialog.getOpenFileNames(self, "Importar imagens de mockup", str(Path.home()),
                                                "Imagens (*.png *.jpg *.jpeg *.webp *.bmp *.gif)")
        self.add_mockup_files([Path(f) for f in files])

    def add_mockup_files(self, files: list[Path]) -> list[str]:
        dest_dir = self.project / "mockups"
        dest_dir.mkdir(exist_ok=True)
        added = []
        for f in files:
            dest = dest_dir / f.name
            if dest.exists():
                dest = dest_dir / f"{dest.stem}-{time.strftime('%H%M%S')}{dest.suffix}"
            shutil.copy2(f, dest)
            added.append(dest.relative_to(self.project).as_posix())
        if added:
            self.add_activity("ok", f"{len(added)} mockup(s) importado(s)")
            self.refresh_mockups()
            for i in range(self.mockup_list.count()):
                if self.mockup_list.item(i).data(Qt.UserRole) == added[0]:
                    self.mockup_list.setCurrentRow(i)
        return added

    def open_mockup(self):
        rel = self._selected_mockup()
        if rel and self.project:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.project / rel)))

    # ------------------------------------------------------------------ IA

    def _reference(self, required: bool = False) -> tuple[str | None, list[dict] | None] | None:
        rel = self._selected_mockup()
        if not rel or not (required or self.use_ref_chk.isChecked()):
            if required:
                QMessageBox.information(self, "Mockups", "Selecione um mockup na lista.")
                return None
            return None, None
        if Path(rel).suffix.lower() in IMAGE_EXT:
            try:
                return rel, [image_for_ai(self.project / rel)]
            except ValueError as e:
                QMessageBox.warning(self, "Mockups", str(e))
                return None
        return rel, None

    def generate_mockup(self):
        if not self.project:
            QMessageBox.information(self, "Mockups", "Abra um projeto primeiro.")
            return
        ref = self._reference()
        if ref is None:
            return
        rel, images = ref
        desc = self.studio_desc.toPlainText()
        screen = self.screen_combo.currentText()
        if not desc.strip() and not SCREENS[screen] and not rel:
            QMessageBox.information(self, "Mockups", "Descreva a tela, escolha um tipo de tela ou selecione "
                                                     "um mockup de referência.")
            return
        target = TARGETS[self.target_combo.currentText()]
        name = slugify(desc.split("\n")[0][:40] if desc.strip() else screen)
        out = f"mockups/{name}-{time.strftime('%m%d-%H%M')}.html"
        stack = self.info.stack if self.info else "tipo não detectado"
        prompt = mockup_prompt(desc, screen, self.style_combo.currentText(), target, stack, rel, bool(images), out)
        self.submit(prompt, images=images)

    def implement_mockup(self):
        ref = self._reference(required=True)
        if not ref:
            return
        rel, images = ref
        stack = self.info.stack if self.info else "tipo não detectado"
        src = "a imagem anexada" if images else rel
        self.submit(f"Implemente no projeto ({stack}) a interface do mockup {rel} (veja {src}). Seja fiel ao "
                    "layout, às cores e aos textos; use a tecnologia de interface que o projeto já usa e siga a "
                    "arquitetura existente, sem remover funcionalidades. Ligue os botões e campos à lógica que já "
                    f"existe. {self.studio_desc.toPlainText().strip()} Rode o build e os testes e resuma o que mudou.",
                    images=images)

    def compare_mockup(self):
        ref = self._reference(required=True)
        if not ref:
            return
        rel, images = ref
        self.submit(f"Compare o mockup {rel} com a interface atual do projeto (leia o código das telas). Liste as "
                    "diferenças por prioridade — layout, cores, textos, componentes faltando, estados — e diga o "
                    "que alterar em cada arquivo para ficar fiel ao mockup. Não altere arquivos.",
                    read_only=True, images=images)

    def review_mockup(self):
        rel = self._selected_mockup()
        images = None
        if rel and Path(rel).suffix.lower() in IMAGE_EXT:
            try:
                images = [image_for_ai(self.project / rel)]
            except ValueError as e:
                QMessageBox.warning(self, "Mockups", str(e))
                return
        alvo = f"o mockup {rel}" if rel else "a interface atual do projeto"
        self.submit(f"Faça uma revisão de usabilidade e acessibilidade de {alvo}: clareza, hierarquia visual, "
                    "contraste (WCAG AA), tamanho de alvos de toque, navegação por teclado, mensagens de erro, "
                    "estados vazios e de carregamento, consistência. Dê sugestões concretas por prioridade. "
                    "Não altere arquivos.", read_only=True, images=images)

    def _search_ui_kits(self):
        stack = (self.info.stack if self.info else "").lower()
        base = "react" if "node" in stack else "pyside6 qt" if "python" in stack else ""
        self.go("atualizar")
        self.profile_combo.setCurrentIndex(0)
        self.piece_query.setText(f"{base} ui components".strip())
        self.search_pieces()

    # ------------------------------------------------------------ anexos do chat

    def attach_image(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Anexar imagens para a IA", str(Path.home()),
                                                "Imagens (*.png *.jpg *.jpeg *.webp *.bmp *.gif)")
        for f in files:
            try:
                self.attached_images.append(image_for_ai(Path(f)))
            except ValueError as e:
                QMessageBox.warning(self, "Anexar", str(e))
        self._refresh_attachments()

    def clear_attachments(self):
        self.attached_images = []
        self._refresh_attachments()

    def _refresh_attachments(self):
        if not hasattr(self, "attach_lbl"):
            return
        names = ", ".join(i["name"] for i in self.attached_images)
        self.attach_lbl.setText(f"📎 {names}" if names else "")
        self.attach_clear.setVisible(bool(self.attached_images))
