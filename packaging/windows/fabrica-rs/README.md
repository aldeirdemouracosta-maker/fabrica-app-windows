# Fábrica App com Ada • Windows x64 • 0.1.0 experimental

Extraia o ZIP inteiro e abra Fabrica.exe. Mantenha os três executáveis juntos. A tela principal requer Windows 10/11 x64 e driver gráfico compatível com wgpu (Direct3D 12 ou Vulkan). O aplicativo não inclui modelo, servidor de IA nem ferramentas de compilação dos projetos.

## Primeiro uso

1. Use Novo projeto para criar Novo-Projeto com README.md na pasta escolhida. Também pode abrir uma pasta ou importar ZIP. Escolha o arquivo na lista inferior.
2. Configure um servidor local com API compatível com OpenAI em /v1. Use llama.cpp (8080), Ollama (11434) ou LM Studio (1234). Com auto, o primeiro modelo retornado por /models será usado. A configuração vale para a sessão.
3. Escreva um pedido na lateral. Enviar consulta a Ada e Propor edição pede um arquivo completo em JSON. Os atalhos preenchem o pedido. O pedido e o arquivo aberto vão para 127.0.0.1. Revise os dados e use somente servidores confiáveis. O indicador registra a última resposta recebida na porta selecionada.
4. Edite ou revise a proposta, confira o diff e confirme. Desfazer gravação vale durante a sessão do projeto. Mudar de pasta limpa o histórico. Guarde um backup. A edição substitui o arquivo e pode mudar seus metadados. Evite alterações simultâneas. O editor nativo opera em um arquivo UTF-8 por vez, até 512 KiB e 48 mil bytes para a IA. A lista é limitada a 3 mil arquivos e omite caminhos ocultos, links e algumas pastas e nomes sensíveis.
5. Testes chama AdaTools.exe com confirmação e usa o projeto gravado em uma cópia temporária. O relatório corresponde à última execução. O módulo Go reconhece projetos Go, Rust, Python e npm. Execute somente código confiável. A cópia não bloqueia rede ou acesso ao computador.
6. Mais opções abre Fabrica-Go.exe em outra janela com WebView2, configuração própria, agente de múltiplos arquivos, conversas, provedores opcionais e ferramentas avançadas. Selecione a pasta novamente. O pacote força o modo sugerir na normalização da configuração Go. Evite editar simultaneamente nas duas janelas.

## Implementação e testes

Rust com eframe/egui para a interface inspirada no painel clássico, retrato de Ada do próprio repositório, SSE2 em Assembly inline para localizar bytes nulos, fallback portátil, cliente HTTP local sem redirecionamentos e revisão antes da escrita. AdaTools reutiliza ziputil e gates. O agente Go original permanece para os recursos ainda sem paridade nativa.

Para compilar a partir da branch completa no Windows x64, instale Rust estável com MSVC, Visual Studio Build Tools com C++, SDK Windows e Go 1.25. Execute ./build.ps1 nesta pasta pelo PowerShell. Os binários ficam em build. O script usa overlay do Go sem alterar o arquivo de configuração original.

O fluxo Ada Windows x64 usa Windows Server 2022 com MSVC e PowerShell. Verifica os três executáveis e a abertura e o fechamento da janela antes de gerar o artefato. Confira o resultado da execução no GitHub Actions. Os testes de IA usam um servidor simulado. Modelos reais e Windows 10/11 em máquina física ainda precisam de validação. Sem assinatura digital.

## Laboratório de testes

Abra Laboratório no menu esquerdo. Fechar a janela não interrompe uma operação já enviada.

- GitHub Actions usa o GitHub CLI no diretório padrão, com gh auth login e acesso ao fluxo ada-windows.yml. A suíte nativa verifica Windows x64 e Ubuntu. O ZIP fica nos artefatos.
- Midscene executa TestRealMidscene no Ubuntu com Chromium e um modelo de visão simulado. A página e o clique são reais. O teste não mede a precisão de um modelo comercial.
- As duas opções usam a branch main de aldeirdemouracosta-maker/fabrica-app-windows. O projeto aberto não é enviado. O histórico mostra oito execuções. Ver resultados abre os logs e artefatos no GitHub.
- VirtualBox local exige instalação padrão. Liste as máquinas e informe o UUID sem chaves. Para restaurar, desligue a máquina, salve um snapshot do estado que deseja preservar e informe o UUID do snapshot de destino. A restauração descarta mudanças posteriores. Iniciar VM abre o convidado sem copiar arquivos ou credenciais para ele.

No Windows, os executáveis esperados ficam em GitHub CLI/gh.exe e Oracle/VirtualBox/VBoxManage.exe dentro de Program Files. No Linux, são aceitos /usr/bin, /usr/local/bin e /snap/bin.
