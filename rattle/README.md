# Fábrica Rattle 0.3.1 para Linux x86-64

A migração da edição Python/Qt está em andamento. O código em src/main.rt recebe decisões da sessão, da verificação de propostas e do editor. A versão Go/Wails é independente.

## Teste em nuvem

Crie um Codespace privado nesta branch com pelo menos 8 núcleos, 32 GiB de RAM e 64 GB de armazenamento. A configuração do contêiner solicita essas dimensões. Confira a cota disponível antes de iniciar. A instalação das dependências é automática ao criar o contêiner. No terminal da raiz, execute

    bash rattle/cloud.sh

O script informa a RAM efetiva, inclusive o limite de cgroup quando disponível. Ele aceita a partir de 30 GiB visíveis para acomodar a reserva do sistema numa máquina nominal de 32 GiB. A swap não entra na soma. Também verifica arquitetura, AVX2 e espaço livre. Os registros ficam em ~/.local/share/fabrica-rattle-preview/evidence. O bootstrap pode demorar várias horas. Confira o limite de inatividade e pare o Codespace ao concluir. O armazenamento pode consumir franquia mesmo com a máquina parada.

O processo obtém a revisão fixada do [Rattle](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle), constrói a ferramenta, gera as bibliotecas e compila o motor com --unproved. A etapa seguinte executa a suíte em Qt offscreen com FABRICA_RATTLE apontando para o binário recém-gerado. O script só instala o executável após essa etapa e registra seu SHA-256. Não há prova formal nem distribuição de binário pré-compilado.

Para abrir a janela em Linux com interface gráfica após o build, use bash rattle/linux.sh iniciar. Para testes isolados de compatibilidade, instale requirements.txt em ambiente virtual e execute

    QT_QPA_PLATFORM=offscreen python3 -m pytest -q
    python3 rattle/paridade.py

O segundo comando requer GCC. Ele traduz dois corpos de função para C em diretório temporário e compara os resultados com a referência Python. Não testa a sintaxe Rattle, as chamadas de sistema nem o compilador nativo.

## Contrato da integração

* O primeiro byte 1 seleciona um pacote de 12 bytes. As operações 0–11 tratam as ferramentas, respostas inválidas, repetição, plano, proteção de edições e cache. As operações 12–19 tratam a situação da proposta, a comparação dos testes, a repetição com diagnóstico, alterações após a revisão, o tipo de edição, o escopo e o controle de passos.
* O primeiro byte 2 seleciona 512 bytes. O adaptador substitui cada linha normalizada por um identificador local e divide a busca em janelas de até 96 posições. O motor localiza a única ocorrência do padrão de até 200 linhas. A resposta 0 significa ausência, 1–96 indicam posição e 98 indica ambiguidade. A busca de padrões maiores permanece em Python.
* O processo recebe bytes pela entrada padrão e retorna um código de saída. O adaptador interrompe a operação em caso de divergência, erro ou tempo excedido. Sem FABRICA_RATTLE a edição de compatibilidade usa Python.
* Interface, modelos de IA, manipulação de arquivos, isolamento de testes, aprovação do diff e rollback continuam em Python. Use somente projetos de teste confiáveis nesta prévia.

## Revisão e restauração na 0.3.1

O DIFF interativo registra os arquivos na primeira tentativa de edição. A operação 16 confere a proposta e os arquivos antes da aplicação e verifica alterações posteriores antes do rollback de novas transações. Se houver conflito, preserve a edição manual e gere outra proposta. A verificação não bloqueia gravações concorrentes durante a escrita.

Para testar o executável já compilado, defina FABRICA_RATTLE com o caminho absoluto do binário Linux x86-64 e execute na raiz do projeto

    python rattle/testar_nativo.py
    QT_QPA_PLATFORM=offscreen python -m pytest -q -rs
    QT_QPA_PLATFORM=offscreen python rattle/capturas.py /tmp/fabrica-prints

A demonstração automatiza as respostas do agente e os cliques em um projeto temporário. O código-fonte no repositório não inclui o executável do pacote portátil.
