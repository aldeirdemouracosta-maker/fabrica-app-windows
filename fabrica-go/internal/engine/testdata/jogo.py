import pygame

LARGURA, ALTURA = 640, 480


class Jogo:
    def __init__(self):
        pygame.init()
        self.tela = pygame.display.set_mode((LARGURA, ALTURA))
        self.x, self.y = 100, 100
        self.pontos = 0
        self.rodando = True

    def tratar(self, evento):
        if evento.type == pygame.QUIT:
            self.rodando = False
        elif evento.type == pygame.KEYDOWN:
            if evento.key == pygame.K_RIGHT:
                self.x += 10
            elif evento.key == pygame.K_DOWN:
                self.y += 10
                self.pontos += 1  # cavou

    def passo(self):
        for evento in pygame.event.get():
            self.tratar(evento)
        self.tela.fill((0, 0, 0))
        pygame.display.flip()


if __name__ == "__main__":
    j = Jogo()
    while j.rodando:
        j.passo()
