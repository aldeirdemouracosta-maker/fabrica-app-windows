# LVCP Design Forge Ultimate 1.0 RC2

Estúdio portátil em português para criar telas, mockups, aberturas, ícones e folhas de sprites. O editor usa HTML, CSS, JavaScript e SVG próprios. Um programa Go para desktop abre o navegador padrão e intermedeia as conexões de IA. Os arquivos não incluem modelos, bibliotecas de ícones de terceiros nem serviços pagos.

## Começar

1. Extraia o ZIP. No Windows x64, execute Design-Forge-windows.exe. O programa é uma compilação de teste sem assinatura digital. No Linux x64, abra o terminal na pasta, rode `chmod +x Design-Forge-linux` e depois `./Design-Forge-linux`.
2. Mantenha o terminal aberto enquanto usa o programa desktop. Se a aba não aparecer, copie o endereço completo exibido no terminal para o navegador. Ele contém um código privado da sessão. Não o compartilhe. Encerre o servidor com Ctrl+C após salvar.
3. Para trabalhar sem servidor, abra Design-Forge.html diretamente no navegador. Todas as ferramentas de edição e exportação funcionam sem internet. A conexão de IA exige o iniciador desktop. Use um navegador moderno, de preferência Chromium.
4. O exemplo Aurora é uma interface de demonstração. O botão de reprodução dentro do projeto é um componente do desenho. Para ver a animação da marca, escolha Abertura e Reproduzir.

## Primeiro projeto

- Clique no + superior. Escolha Aurora, Trilhas, Acesso ou uma tela em branco. Renomeie o projeto no cabeçalho. O nome também aparece na abertura.
- Selecione um item da tela ou uma camada da lista à esquerda. Arraste para mover e use a alça para redimensionar. Ajuste coordenadas, texto, cores, opacidade e ordem à direita. Use o olho para ocultar uma camada. A lista começa pela camada superior.
- Em Prancheta, altere tamanho, fundo e destaque. Alterar a cor de destaque também muda objetos com aquela cor exata. O número de contraste é uma comparação simples entre as cores indicadas, sem analisar imagens de fundo, camadas intermediárias ou transparência.
- Para apresentar uma captura própria, escolha uma tela em branco, defina as dimensões, insira a imagem e ajuste a posição e o tamanho. Escolha uma moldura em Mockup. Use proporção retrato para celular e paisagem para notebook.
- Na aba Ícones, escolha um símbolo. Também é possível desenhar em grade 12 × 12 ou colar apenas o atributo d de um caminho SVG em coordenadas 24 × 24. A opção Vetor e a opção Pixel guardam, cada uma, um desenho por projeto. Para uma imagem transparente, desative Fundo visível. Use um símbolo simples para o tamanho 16 px.
- Em Sprites, clique para selecionar ou retirar ícones. Ajuste colunas, tamanho das células e estados. O ZIP contém a folha em SVG e PNG, um JSON com x, y, w, h em pixels a partir do canto superior esquerdo e os vetores individuais. A ordem dos estados é normal, ativo, inativo.
- Em Abertura, defina marca, cores, duração e movimento. O tamanho acompanha a prancheta. Exporte SVG animado, Lottie com duas imagens PNG embutidas ou WebM. Mantenha a aba ativa durante a gravação. WebM depende de MediaRecorder e tem lado maior limitado a 1440 px. A abertura exportada é um recurso gráfico a integrar ao aplicativo.
- Exporte a interface em SVG, PNG ou ZIP com HTML, CSS, JSX e tema. O código segue as posições das camadas. Os botões não têm regras de negócio ou navegação vinculada. A versão React exige um projeto React com suporte a JSX e CSS. O pacote de ícones contém ICO, ICNS, SVG e 11 tamanhos de PNG.

## Salvar e recuperar

**Acervo do desktop.** O aplicativo tenta recuperar o último rascunho ao abrir. Aguarde a mensagem “Rascunho salvo” antes de encerrar. No botão Acervo, escolha Guardar para manter um projeto em uma das seis posições separadas. Abrir carrega a cópia. Para gravar alterações nessa posição, clique em Substituir e confirme. Excluir apaga a posição selecionada após confirmação. São arquivos locais em texto simples. Use uma instância de cada vez.

O Windows usa %APPDATA%\LVCP\DesignForge. O Linux usa a pasta de configuração do usuário, normalmente ~/.config/LVCP/DesignForge. A variável FORGE_HOME permite trocar a pasta. O arquivo projeto-0.forge é o rascunho automático. As posições 1 a 6 são manuais. Em caso de conflito entre abas, exporte o trabalho antes de recarregar. Não use o acervo como sua única cópia.

**Backup portátil.** Use o disquete ou Ctrl+S para baixar um arquivo .forge e a pasta para reabri-lo. Projetos da RC1 continuam no formato 1. Para migrar, salve o projeto na versão anterior e abra o arquivo na nova. No HTML avulso, o rascunho depende do armazenamento disponível no navegador. As imagens são incorporadas e as credenciais de IA ficam de fora do projeto.

Ctrl+Z desfaz, Ctrl+Y refaz, Ctrl+D duplica, Delete remove, Esc limpa a seleção. As setas movem o item e Shift acelera o movimento. Atalhos de edição operam fora dos campos de texto. São aceitas até 180 camadas, 24 ícones por folha, arquivos de projeto de até 64 MB e imagens PNG, JPEG e WebP de até 16 MB na entrada. Imagens grandes são reduzidas para até 1800 px de lado. O projeto pode ultrapassar o limite se incorporar muitas imagens. Use cópias menores.

## Assistente IA

1. Inicie um servidor de inferência no computador e carregue um modelo de instruções. O assistente não baixa pesos nem controla GPU. Em modo sem internet, confirme que o servidor tem todos os arquivos e não encaminha pedidos a serviços externos.
2. Escolha Assistente IA no aplicativo desktop. Os endereços iniciais são http://127.0.0.1:11434/v1 para Ollama, http://127.0.0.1:1234/v1 para LM Studio e http://127.0.0.1:8080/v1 para llama.cpp. Ajuste a porta conforme seu servidor. Use Listar ou informe o identificador exato.
3. Comece com Personalizar modelo de tela. Experimente “Crie uma tela de login para o aplicativo Floresta, com destaque #158544 e fundo #ffffff. Use o botão Entrar.” Confira a proposta e aplique. Um único código hexadecimal no pedido é tratado como destaque. Para dois, escreva “destaque” e “fundo” antes de cada valor.
4. Criar tela por camadas pede um projeto JSON ao modelo. Desenhar ícone vetorial pede um caminho SVG. A qualidade e a validade do JSON dependem do modelo. Revise a prévia antes de aplicar. Uma nova tela substitui o projeto atual e pode ser desfeita.
5. Para uma API externa, escolha a opção HTTPS, confira o domínio e o caminho base, informe modelo e chave e marque a autorização. A ponte envia o texto do pedido, instruções de formato e identificador do modelo. Não envia a prancheta ou outras camadas. O provedor pode cobrar e registrar pedidos. Não cole dados sigilosos em prompts. A chave é enviada ao destino configurado e o campo é apagado ao fechar o painel. Não há troca automática de local para nuvem.
6. Servidores compatíveis devem expor /models para listar e /chat/completions sem streaming para texto. Para imagens, a rota /images/generations deve retornar data[0].b64_json. APIs com protocolos próprios necessitam de adaptador. A ponte limita respostas a 32 MiB e solicitações a 8 MiB.
7. Em ComfyUI local, informe a base sem /v1, normalmente http://127.0.0.1:8188. Cole um fluxo seu exportado em formato API que tenha SaveImage. Substitua o texto do prompt positivo pelo marcador {{prompt}} dentro das aspas. Use apenas fluxos e nós confiáveis. O editor envia o fluxo integral, consulta a fila por até cinco minutos e oferece a primeira imagem de saída para inserção. Fechar o painel pode deixar o processamento em andamento no servidor.

## Verificação e fontes

O Windows inclui Verificar-Windows.cmd e Testes-Forge.exe. Extraia a pasta inteira antes do teste. O .cmd executa as verificações em um diretório temporário, abre o servidor em modo de teste sem interface, compara o HTML completo, confere o acervo e imprime o caminho do relatório em %TEMP%. O código de saída 0 indica êxito desses testes. Essa verificação não cobre o navegador padrão, a GPU ou uma API comercial. O binário de diagnóstico não requer credenciais. Não envie seu código de sessão.

Veja o relatório de QA. No pacote de fontes, rode `python3 build.py` para gerar a variante HTML. Para gerar os dois executáveis use `DESKTOP=1 python3 build.py` com o compilador da linguagem Go no PATH. O parâmetro GOCMD permite especificar o caminho do compilador. Não há dependências externas em produção além do navegador e do servidor de IA opcional.
