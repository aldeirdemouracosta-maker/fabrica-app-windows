"""Estúdio de mockups, imagens para a IA e página Git na janela."""

import base64
import shutil

import pytest

pytest.importorskip("PySide6")

from PySide6.QtGui import QColor, QImage

from fabrica.agent.agent import Agent
from fabrica.core import gitops
from fabrica.providers.anthropic_provider import AnthropicProvider
from fabrica.providers.base import IMAGE_PLACEHOLDER, ToolCall, Turn
from fabrica.providers.local_provider import LocalProvider
from fabrica.ui.studio_page import image_for_ai, list_mockups, mockup_prompt, slugify
from tests.test_agent import ScriptedProvider
from tests.test_ui import app, wait_until  # noqa: F401  (fixture)
from tests.test_ui_features import _window

IMG = {"media_type": "image/png", "data": "QUJD", "name": "tela.png"}


class VisionProvider(ScriptedProvider):
    def __init__(self, turns):
        super().__init__(turns)
        self.images = []

    def add_user(self, text, images=None):
        super().add_user(text)
        self.images.append(images)


def _png(path, w=40, h=30):
    img = QImage(w, h, QImage.Format_RGB32)
    img.fill(QColor("#22b8ff"))
    assert img.save(str(path))
    return path


# ------------------------------------------------------------------ provedores

def test_openai_style_image_message_and_state_strips_it():
    p = LocalProvider("http://x", "gemma4", "sis")
    p.add_user("reproduza", [IMG])
    content = p.messages[-1]["content"]
    assert content[0] == {"type": "text", "text": "reproduza"}
    assert content[1]["image_url"]["url"] == "data:image/png;base64,QUJD"
    assert p._has_images()
    saved = p.export_messages()
    assert saved[-1]["content"][1] == {"type": "text", "text": IMAGE_PLACEHOLDER}
    assert p.messages[-1]["content"][1]["type"] == "image_url"   # a conversa em uso continua com a imagem


def test_anthropic_image_message():
    p = AnthropicProvider("", "claude-opus-5", "sis", client=object())
    p.add_user("veja", [IMG])
    img, txt = p.messages[-1]["content"]
    assert img == {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "QUJD"}}
    assert txt == {"type": "text", "text": "veja"}
    p.add_user("sem imagem")
    assert p.messages[-1] == {"role": "user", "content": "sem imagem"}


def test_non_vision_model_error_is_explained():
    class Resp:
        status_code = 400
        text = '{"error":"model does not support image input"}'

        def close(self):
            pass

    class Session:
        headers = {}

        def post(self, *a, **k):
            return Resp()

    from fabrica.providers.base import ProviderError
    p = LocalProvider("http://x", "qwen2.5-coder:3b", "sis", session=Session())
    p._stream_options = False
    p.add_user("veja", [IMG])
    with pytest.raises(ProviderError, match="não enxerga imagens"):
        p.run_turn(lambda t: None, lambda: False)


# ------------------------------------------------------------------ estúdio (funções)

def test_studio_helpers(app, tmp_path):
    (tmp_path / "mockups" / "v1").mkdir(parents=True)
    _png(tmp_path / "mockups" / "v1" / "login.png")
    (tmp_path / "mockups" / "painel.html").write_text("<html></html>", encoding="utf-8")
    (tmp_path / "mockups" / "notas.txt").write_text("x", encoding="utf-8")
    assert set(list_mockups(tmp_path)) == {"mockups/v1/login.png", "mockups/painel.html"}
    assert slugify("Tela de Configurações & Perfil!") == "tela-de-configuracoes-perfil"
    big = _png(tmp_path / "grande.png", 4000, 1000)
    data = image_for_ai(big)
    back = QImage.fromData(base64.b64decode(data["data"]))
    assert max(back.width(), back.height()) == 1568 and data["media_type"] == "image/png"
    with pytest.raises(ValueError):
        image_for_ai(tmp_path / "mockups" / "notas.txt")
    text = mockup_prompt("pedidos da padaria", "Tela de login", "Claro minimalista", "html", "Python", "m.png", True,
                         "mockups/x.html")
    assert "mockups/x.html" in text and "imagem anexada" in text and "padaria" in text and "sem internet" in text
    impl = mockup_prompt("", "Painel (dashboard)", "Corporativo", "impl", "Node.js", None, False, "")
    assert "Implemente no projeto (Node.js)" in impl and "painel com menu lateral" in impl


# ------------------------------------------------------------------ estúdio (janela)

def test_studio_generates_mockup_from_image(app, tmp_path, monkeypatch):
    project = tmp_path / "projeto"
    project.mkdir()
    window = _window(tmp_path, monkeypatch)
    window.open_project(project)
    window.mode_combo.setCurrentIndex(window.mode_combo.findData("auto"))
    window.go("studio")
    [rel] = window.add_mockup_files([_png(tmp_path / "rascunho.png")])
    assert rel == "mockups/rascunho.png" and window._selected_mockup() == rel

    def write_mockup():
        return Turn(tool_calls=[ToolCall("1", "write_file", {"path": "mockups/login-nova.html",
                                                            "content": "<html>login</html>"})], stop="tool_use")

    provider = VisionProvider([write_mockup(), Turn(text="Mockup criado.", stop="end")])
    window.agent = Agent(provider, project)
    window.studio_desc.setPlainText("tela de login da padaria")
    window.screen_combo.setCurrentText("Tela de login")
    window.generate_mockup()
    wait_until(app, lambda: window.thread is None)
    [imgs] = provider.images
    assert imgs and imgs[0]["name"] == "rascunho.png"
    request = provider.history[0][1]
    assert "padaria" in request and "mockups/tela-de-login-da-padaria-" in request
    assert "📎 1 imagem" in window.chat.toPlainText()
    items = [window.mockup_list.item(i).data(0x0100) for i in range(window.mockup_list.count())]
    assert "mockups/login-nova.html" in items
    window.close()


def test_chat_attachment_is_sent_once(app, tmp_path, monkeypatch):
    project = tmp_path / "p"
    project.mkdir()
    window = _window(tmp_path, monkeypatch)
    window.open_project(project)
    provider = VisionProvider([Turn(text="Vejo um botão azul.", stop="end"), Turn(text="ok", stop="end")])
    window.agent = Agent(provider, project)
    window.attached_images = [IMG]
    window._refresh_attachments()
    assert "tela.png" in window.attach_lbl.text()
    window.big_prompt.setPlainText("o que acha?")
    window._send_big()
    wait_until(app, lambda: window.thread is None)
    assert provider.images == [[IMG]] and window.attached_images == [] and window.attach_lbl.text() == ""
    window.submit("e agora?")
    wait_until(app, lambda: window.thread is None)
    assert provider.images[-1] is None
    window.close()


# ------------------------------------------------------------------ Git na janela

@pytest.mark.skipif(shutil.which("git") is None, reason="git não instalado")
def test_git_page_init_and_auto_commit(app, tmp_path, monkeypatch):
    project = tmp_path / "p"
    project.mkdir()
    (project / "index.html").write_text("<h1>oi</h1>", encoding="utf-8")
    window = _window(tmp_path, monkeypatch)
    window.open_project(project)
    window.go("git")
    wait_until(app, lambda: window.git_state is not None)
    assert not window.git_state.is_repo and window.git_init_btn.isVisibleTo(window)

    gitops.run_git(project, "init", "-b", "main")        # identidade antes do primeiro commit
    gitops.set_identity(project, "Teste", "t@example.com")
    window.git_init()
    wait_until(app, lambda: window.git_state and window.git_state.is_repo and window.git_commits)
    assert window.git_commits[0].subject == "Versão inicial (Fábrica App)"
    assert window.commit_table.rowCount() == 1

    window.mode_combo.setCurrentIndex(window.mode_combo.findData("auto"))
    provider = ScriptedProvider([
        Turn(tool_calls=[ToolCall("1", "write_file", {"path": "app.js", "content": "1"})], stop="tool_use"),
        Turn(text="feito", stop="end"),
    ])
    window.agent = Agent(provider, project)
    window.submit("crie o app.js\ncom detalhes")
    wait_until(app, lambda: window.thread is None)
    wait_until(app, lambda: len(gitops.log(project)) == 2)
    assert gitops.log(project)[0].subject == "Fábrica: crie o app.js"
    wait_until(app, lambda: len(window.git_commits) == 2)

    window.auto_commit_chk.setChecked(False)
    assert window.store.load().git_auto_commit is False
    window.bg.wait_all(3000)
    window.close()
