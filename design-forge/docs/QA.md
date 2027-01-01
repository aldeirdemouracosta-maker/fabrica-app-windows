# LVCP Design Forge Ultimate 1.0.0 • Verificação de 01/01/2027

## Sistemas e resultados

A primeira execução nativa da versão candidata passou no Windows Server 2025 e no Ubuntu 26.04, ambos x64. O GitHub Actions compilou os mesmos executáveis e o mesmo HTML nos dois sistemas. Seus hashes SHA-256 coincidiram com a compilação local. O editor e os executáveis da versão 1.0.0 mantêm esses arquivos. A etapa final acrescenta a extração do pacote em uma pasta com acentos e espaços e o início do aplicativo extraído. No Windows, também chama Verificar-Windows.cmd --ci para executar o diagnóstico sem pausa. No Linux, o teste exige que o ZIP preserve o bit de execução.

- Primeira execução nativa com os testes corrigidos e os binários de referência
  https://github.com/aldeirdemouracosta-maker/fabrica-app-windows/actions/runs/53166941689
- Execuções da branch exclusiva, incluindo a verificação dos pacotes
  https://github.com/aldeirdemouracosta-maker/fabrica-app-windows/actions/workflows/design-forge.yml?query=branch%3Aqa%2Fdesign-forge-ultimate-1.0

A suíte executa go vet e quatro testes Go, incluindo o início do programa real, validação do HTML servido, persistência, rotas e ponte de IA. O teste de interface usa Chromium automatizado. Ele verifica edição, histórico, Acervo, abertura de arquivos, visualização em largura móvel, exportação de interface e código, mockup, abertura SVG, WebM e Lottie, ícones e sprites, incluindo o atlas de exemplo com 39 quadros. Também abre o HTML offline e verifica o console.

## Correções verificadas desde a RC1

1. O rascunho é recuperado em outra porta após reiniciar o servidor.
2. A folha com 24 ícones em três estados funciona em uma coluna de 256 px.
3. Um símbolo personalizado vazio abre o editor de pixels.
4. Ao mover um elemento pelo teclado, parte dele permanece na prancheta.
5. O SVG respeita a desativação de negrito nos botões.
6. Caracteres de controle inválidos são filtrados na saída SVG.

## IA e limites

Em Linux, um teste separado de inferência real em CPU usou Qwen2.5-Coder-0.5B-Instruct Q4_K_M com um adaptador de teste node-llama-cpp e gramática JSON. O editor aplicou a proposta Floresta com sete camadas e manteve o destaque solicitado #158544. O mesmo ensaio compilou JSX, abriu a animação em lottie-web e identificou vídeo WebM VP8 com 1040 × 670 pixels.

Quatro testes HTTP simulados cobrem tela, caminho vetorial, imagem em base64 e ComfyUI. A suíte não executa APIs comerciais, geração real de imagem, servidores originais de cada fornecedor ou testes físicos nas GPUs P100 e RX 580. Os modelos são opcionais e externos. O navegador é controlado pelo teste, sem verificar a abertura automática pelo navegador padrão do usuário. O EXE não tem assinatura digital. Windows 10 e 11 de uso pessoal não foram ensaiados separadamente.

## Reproduzir

Use Python 3.12, Go 1.27.5, Pillow e Playwright com Chromium. Na pasta design-forge, em Bash, execute DESKTOP=1 python build.py. Em desktop, execute go vet ./... e go test -buildvcs=false -count=1 -v ./... . Volte para design-forge e execute, em ordem, python qa/regression.py, python qa/browser.py, python qa/providers.py, python package.py out e python qa/package_test.py. Para a extração no Linux, instale unzip. Os comandos completos estão em .github/workflows/design-forge.yml na raiz do pacote de fontes.

Para os testes opcionais, CHROME define o caminho do navegador, ESBUILD aponta para esbuild, LOTTIE_JS para lottie.min.js e PROBE=1 habilita ffprobe. O procedimento do adaptador de CPU consta no histórico QA-RC1.md. A pasta evidence do pacote de fontes entregue separadamente inclui os resultados desta versão. Não compartilhe o código de sessão do aplicativo.
