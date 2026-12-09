# Teste de tela do jogo: sem janela de verdade (driver "dummy" do SDL).
import os
import sys
import pathlib

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import pygame  # noqa: E402
from jogo import Jogo  # noqa: E402


def apertar(jogo, tecla):
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=tecla))
    jogo.passo()


def test_seta_direita_anda():
    j = Jogo()
    x = j.x
    apertar(j, pygame.K_RIGHT)
    assert j.x == x + 10


def test_cavar_ganha_ponto():
    j = Jogo()
    apertar(j, pygame.K_DOWN)
    assert j.pontos == 1


def test_fechar_janela_para_o_jogo():
    j = Jogo()
    pygame.event.post(pygame.event.Event(pygame.QUIT))
    j.passo()
    assert not j.rodando
