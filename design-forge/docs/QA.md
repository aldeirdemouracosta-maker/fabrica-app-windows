# LVCP Design Forge Ultimate 1.0 RC2 • ensaios de 01/01/2027

**Resultado LOCAL_TESTED_WITH_BLOCKS.** A compilação está disponível para avaliação. Faltam evidências de execução em Windows nativo para homologação definitiva. Os códigos-fonte incluem os registros da RC1, testes atualizados e o fluxo de integração contínua.

## Falhas reproduzidas e corrigidas
|Caso|RC1|RC2|
|---|---|---|
|Rascunho ao reiniciar em outra porta|Falhou|Passou com arquivo local|
|PNG com 24 ícones × 3 estados em uma coluna de 256 px|Falhou|Passou em 256 × 18432 px|
|Símbolo personalizado vazio|Invisível|Abre editor de pixels|
|Setas no teclado além da borda|Objeto desaparecia|Mantém parte visível|
|Botão sem negrito no vetor|Ignorava ajuste|Respeita ajuste|
|Caractere de controle no texto|SVG inválido|Filtra na saída|

Foram seis falhas em seis casos adicionais na versão anterior e zero falhas nos mesmos casos após as alterações. Os testes originais da RC1 já passavam no Linux. Veja evidence/RC1-regression.log, fixes.log e RC1-linux.log.

## Linux x64 no ambiente de nuvem

Binário Linux executado com Chromium headless 143 via Playwright. O registro browser.log tem 21 marcações de aprovação, incluindo a gravação, abertura e remoção no acervo, reabertura do arquivo portátil, edição, tratamento de arquivo inválido, interface a 390 px e ausência de erros de console. As marcações registram etapas de uma suíte integrada. Os testes validaram os pacotes de ícones e as 39 imagens do atlas de exemplo. O código JSX compilou com esbuild, React externo. O Lottie abriu no player lottie-web. O ffprobe identificou o vídeo WebM VP8 com 1040 × 670. Os quatro testes Go passaram em Linux, incluindo início do binário real sem abrir a janela, resposta HTTP, controle de concorrência entre abas e persistência. O go vet não emitiu diagnóstico.

## Windows x64 em compatibilidade

Executamos os binários PE de 64 bits em Wine 10, dentro de uma VM Debian isolada com QEMU TCG sem rede externa, com a interface local de loopback disponível. Uma execução inicial no ambiente principal não iniciou o Wine. Na VM foi necessário ajustar a inicialização do ambiente de compatibilidade sem área de trabalho e redirecionar o console. Houve problemas de bibliotecas, tempo limite e memória nos preparativos. O ensaio final terminou com código 0. Os hashes do executável, verificador e HTML coincidem com os arquivos distribuídos. Os quatro testes Go para Windows passaram, incluindo início do .exe, requisição local e acervo isolado. Uma consulta independente comparou o HTML servido pelo .exe byte a byte. Veja evidence/windows-wine.log e build.sha256.

Este ensaio não verifica o Windows nativo, a abertura automática do navegador padrão, a execução do .cmd pelo Windows, o antivírus ou a interação visual com o desktop Windows. A suíte visual rodou no Linux. O EXE não possui assinatura digital.

## IA e integrações

- Inferência real em CPU com Qwen2.5-Coder-0.5B-Instruct Q4_K_M e adaptador local de testes node-llama-cpp 3.14.5 com gramática JSON, sem serviço pago. O modelo propôs o tema Floresta. O editor preservou a cor informada #158544, aplicou sete camadas e desfez a troca. Resultado bruto em qwen.log.
- Quatro ensaios com respostas HTTP simuladas verificaram geração de tela livre, caminho SVG, imagem em base64 e integração de fila, consulta e download do ComfyUI. Registros em providers.log. A geração real de imagem, o envio para APIs comerciais e a validação física das GPUs P100 e RX 580 não foram executados. Nenhum peso de IA está incluído.
- Não foram executados LVQA/VHQA, ausentes no ambiente. A revisão humana permanece pendente.

## Repetir a verificação

O fluxo .github/workflows/design-forge.yml pode ser iniciado manualmente em repositório autorizado no qual os fontes estejam na raiz. Ele usa Windows e Ubuntu, sem credenciais de IA. O fluxo foi preparado e seu YAML foi analisado, sem disparo no GitHub. Não houve publicação em repositório público.

O pacote Windows inclui o arquivo Verificar-Windows.cmd. Extraia todo o ZIP e execute o verificador. O relatório vai para a pasta temporária do usuário. Ele utiliza os testes Go e não substitui a suíte de navegador.

Para repetir em Linux, use Python 3.12, Go 1.27.5, Pillow e Playwright com Chromium. Rode DESKTOP=1 python3 build.py, depois go test -count=1 -v ./... e go vet ./... na pasta desktop. Na raiz, execute python3 qa/regression.py, python3 qa/browser.py e python3 qa/providers.py. A variável CHROME define o caminho opcional do Chromium, ESBUILD habilita a compilação JSX, LOTTIE_JS aponta para o arquivo do player e PROBE=1 exige ffprobe. Para o ensaio opcional de CPU, o procedimento e o hash do modelo estão em QA-RC1.md. Arquivos históricos em qa/rc1/ referem-se à execução anterior. Os registros da RC2 estão em evidence/. Não distribua o código de sessão exibido pelo terminal do iniciador.
