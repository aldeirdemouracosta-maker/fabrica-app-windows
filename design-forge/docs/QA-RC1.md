# Verificação da versão 1.0 RC1

Estado LOCAL_TESTED_WITH_BLOCKS. Compilação cruzada em Linux com Go 1.27.5, sem CGO. Execução local do binário Linux x64 e do HTML no Chromium headless. Nenhum artefato anterior foi substituído. O esqueleto inicial ainda não possuía código compilável. O registro before.txt contém essa verificação inicial. O inventário e o plano estão em docs no pacote de fontes.

## Aprovado no ambiente de teste

- Dois testes Go passaram e go vet não apresentou diagnóstico. Foram verificadas rotas, restrição de endereços, origem da chamada, código de sessão e cabeçalho de autenticação em servidor de teste.
- Execução do binário Linux, abertura do exemplo Aurora, edição, arraste, histórico, duplicação, exclusão, importação PNG, persistência do rascunho HTML, download e reabertura de arquivo idêntico, rejeição de imagem inválida e largura de tela de 390 px nas cinco áreas. Não houve erros de console no ciclo final.
- Abertura do HTML gerado, leitura de SVG e PNG, decodificação de ICO, ICNS e PNGs, leitura de ZIP e verificação de 39 quadros não vazios da folha de teste. JSON de abertura reproduzido com lottie-web 5.13.0. WebM identificado por ffprobe como VP8 de 1040 × 670. A validação do JSX foi limitada à presença no pacote.
- Uma inferência real em CPU pelo executável Linux, via adaptador de teste node-llama-cpp 3.14.5 com gramática JSON. Modelo Qwen2.5-Coder-0.5B-Instruct Q4_K_M do repositório Qwen/Qwen2.5-Coder-0.5B-Instruct-GGUF. SHA-256 local 1d9614638d18024d0fbb36575a15f1302a3adf044df10345688ec4f6e1c4ff32. A saída bruta usou #138544. O editor passou a preservar #158544 do pedido e aplicou o tema Floresta ao modelo de login com sete camadas. O teste desfez a troca. Esse ensaio cobre personalização de modelo, não criação livre de tela por IA.
- Quatro cenários com respostas HTTP simuladas passaram no navegador. Incluem layout JSON, caminho vetorial, imagem em base64 e o ciclo de fila, consulta e leitura do ComfyUI.
- O conjunto de testes foi corrigido para aguardar a interface sem avaliação dinâmica bloqueada pela política do navegador, distinguir o botão de inserção das camadas homônimas e contar as imagens renderizadas fora das definições do Lottie.

## Limites da validação

Cinco grupos ficaram sem validação direta. (1) Windows x64, com formato PE32+ conferido, sem execução em Windows. (2) GPU P100 e RX 580, não disponíveis neste teste. (3) APIs comerciais e motores reais de imagem, sem chaves ou instalações. (4) Ensaios com os servidores originais Ollama, LM Studio e llama.cpp, Firefox e outros navegadores. (5) LVQA/VHQA, ausentes. Revisão humana pendente. Esses itens impedem classificar a versão como homologada para todos os ambientes.

## Repetição

No pacote de fontes, gere o HTML antes de executar go test na pasta desktop. Para QA de interface, gere também o binário Linux. Instale Playwright para Python, Chromium e Pillow em ambiente de testes. Rode python3 qa/browser.py e python3 qa/providers.py. CHROME indica o binário do navegador quando necessário. PROBE=1 habilita ffprobe e LOTTIE_JS aponta para lottie.min.js. Para repetir a inferência de CPU, instale node-llama-cpp e seu pacote de plataforma em ambiente de testes, defina GGUF como o caminho dos pesos e rode node qa/adapter.mjs. No mesmo ambiente de rede, rode o teste com REAL_AI=http://127.0.0.1:18080/v1. O adaptador é uma ferramenta de teste local sem autenticação e só atende ao cenário de tema. Encerre-o após o teste.
