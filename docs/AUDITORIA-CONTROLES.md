# Auditoria funcional dos controles

Atualização de 19/10/2026: a suíte completa passou com **178 testes**, incluindo o
novo menu **Terminal / agentes com login** (agora 19 ações em Config). O terminal
também passou em 35 testes no Ubuntu. Veja [o relatório de implementação](IMPLEMENTACAO-HIBRIDA.md).
As contagens abaixo documentam a auditoria original de 18/10.

Auditado em 18/10/2026 no Windows com Python 3.12 e PySide6 6.12. Escopo: interface desktop redesenhada a partir da referência do usuário, botões, menus, editor, arquivos, configuração, execução e exportação.

**Resultado:** 152 testes aprovados na suíte completa, sem falhas; 33 botões na tela inicial, 18 ações no menu Config e 12 atalhos inventariados. Os testes incluem os controles de 14 diálogos, incluindo a configuração inicial, o menu de contexto e estados com e sem projeto, proposta, transação, modelo e execução. A contagem não significa que 152 funções distintas ou todos os serviços externos foram validados em produção.

**Método:** cliques automatizados nos widgets Qt, sinais, QAction, teclado real via QTest, eventos de arrastar/soltar, projetos temporários e verificação do resultado em arquivos/estado. As operações de IA e o benchmark de inferência usam respostas controladas nos testes; nenhum modelo real foi chamado. As capturas são da aplicação Qt renderizada em modo offscreen, com fontes do Windows, e foram abertas e inspecionadas. A moldura nativa DWM não aparece nessas capturas.

## Separação: funcional, limitado, decorativo e sem uso

| Categoria | O que pertence a ela | Conclusão |
| --- | --- | --- |
| Funcional local | Abrir/importar projeto, criar arquivos/pastas, editor, busca, salvar/checkpoint, DIFF/rollback, gates, cancelamento, exportação ZIP, configurações, políticas, recuperação, suporte, atalhos e painéis | Há ação real e resultado verificado. |
| Funcional com dependências | Analisar, Corrigir, Gerar interface, Explicar, Enviar, descobrir/testar modelos, benchmark de inferência e atualização | O encadeamento local foi testado; a execução real depende de provedor/modelo/rede ou de releases publicadas. Não é correto afirmar que a IA está funcionando com um modelo real nesta máquina. |
| Implementado com limite de escopo | Registro, Visual Lab, Build, Conclusão e Execução Segura | São úteis, mas fazem menos do que algumas áreas da imagem de referência sugerem. Detalhes abaixo. |
| Decorativo deliberado | Cenário robótico, retrato estático, logotipos, slogan e cores | Não executam tarefas. Foram preservados porque fazem parte da interface solicitada. Não são vendidos como IA ativa ou automação. |
| Código/indicadores sem utilidade removidos | Construtores antigos, CSS duplicado, indicador de GPU sem medição e indicadores/atividades fictícios | Eliminados ou substituídos. Nenhum dos 33 botões principais ficou sem conexão. |

### Limites importantes de escopo

- **Registro:** é um leitor de eventos e saídas, não um shell interativo. O rótulo Terminal foi substituído para representar a capacidade real.
- **Visual Lab / HTML:** prévia estática do HTML aberto no editor. Não executa JavaScript, não é navegador e não realiza comparação visual automática.
- **Gerar interface:** usa a tarefa `ui` para pedir uma proposta de código ao agente. Não é um construtor visual de arrastar componentes nem garante um resultado sem configurar a IA.
- **Build / ZIP portátil:** exibe resultados dos gates e exporta código/arquivos com hash. O botão não compila um `.exe` nem cria um instalador automaticamente.
- **Conclusão:** mede somente a proporção de gates aprovados. Não prova que toda a aplicação do projeto está pronta. Resultados anteriores são invalidados após mudanças.
- **Execução Segura:** utiliza cópia temporária, timeout e controle de processos; no Windows tenta usar Job Object. A rede não é bloqueada pelo sistema operacional nesta versão.
- **Agente IA na navegação:** abre/foca a assistente; não cria um segundo agente autônomo independente.
- **Figura da assistente:** imagem estática, sem animação, voz ou comportamento próprio.

## Botões da tela principal: ação esperada e situação

| Botão | Resultado esperado | Situação |
| --- | --- | --- |
| Tema | Alterna cores claras/escuras, mantendo leitura do editor | Funcional; capturas dos dois temas |
| Config | Abre menu com acesso aos módulos existentes | Funcional; 18 ações roteadas |
| Ajuda | Abre guia em diálogo, com Fechar funcional | Funcional |
| Início | Foca a área de registro do painel principal | Atalho funcional |
| Projeto | Foca o explorador; sem projeto oferece abrir pasta | Funcional |
| Conclusão | Abre resultados dos gates | Atalho funcional |
| Agente IA | Mostra painel e foca entrada da assistente | Atalho funcional |
| Visual Lab | Abre a prévia estática | Funcional com limite descrito |
| Execução Segura | Abre gates e registra as garantias reais | Atalho funcional; não é um novo motor de isolamento |
| Alterações | Abre DIFF | Funcional |
| Editor de Código | Abre a área do editor | Funcional |
| Gates e Testes | Abre resultados de validação | Funcional |
| Sistema | Abre diagnóstico de hardware/runtimes | Funcional local; alguns detalhes dependem de ferramentas instaladas |
| Configuração | Abre perfis de IA | Funcional |
| Analisar projeto | Envia contexto para a tarefa analysis | Provedor controlado no teste; IA real pendente |
| Corrigir erros | Gera proposta e DIFF sem escrever automaticamente | Provedor controlado no teste |
| Gerar interface | Gera proposta pela tarefa ui | Provedor controlado; sem editor visual dedicado |
| Explicar código | Envia arquivo/seleção para tarefa code | Provedor controlado no teste |
| Aplicar DIFF | Confirma, cria backup e grava alterações | Funcional; desabilitado quando não há proposta |
| Rejeitar | Descarta proposta sem alterar arquivos | Funcional; desabilitado sem proposta |
| Rollback | Confirma e desfaz a última transação | Funcional; desabilitado sem transação |
| Enviar | Envia mensagem ao chat e exibe resposta/erro | Provedor controlado; preserva texto quando offline |
| Ver registro completo | Foca registro persistente | Atalho funcional |
| IMPORTAR ZIP | Importa e verifica conteúdo e caminhos | Funcional; importação real e recusas testadas |
| ABRIR PROJETO | Carrega pasta, árvore e metadados | Funcional |
| Executar gates | Valida arquivos salvos em cópia temporária | Funcional; bloqueia início com edições não salvas |
| Cancelar execução | Solicita interrupção do worker/processos | Funcional; habilitado somente durante execução |
| Gerar ZIP portátil | Cria ZIP, informa tamanho e SHA-256 | Funcional; não cria executável |
| HTML | Renderiza o HTML do editor na aba Visual | Funcional estático |
| Limpar | Limpa a saída atual; no DIFF pendente rejeita a proposta | Funcional; não apaga logs persistidos |
| Novo | Cria arquivo dentro do projeto e abre no editor | Funcional; nomes inválidos/escape recusados |
| Pasta | Cria pasta dentro do projeto | Funcional |
| Atualizar | Recarrega árvore de arquivos | Funcional |

## Menus, diálogos e controles adicionais

| Grupo | Controles verificados | Evidência e limite |
| --- | --- | --- |
| Perfis IA | Novo, Excluir, Salvar perfil, Definir como ativo, Descobrir modelos, Testar conexão | Persistência e seleção verificadas; conexão/descoberta positivas com respostas controladas. Armazenamento de chave não foi testado com segredo real. |
| Modelos por tarefa | Modelos em cada tarefa, Salvar roteamento | Abertura/descoberta vazia e persistência de perfil/modelo verificadas. |
| Políticas | Salvar políticas e orçamento | Arquivos persistidos e valores relidos. |
| Privacidade | Salvar modo e Salvar política do projeto | Modo offline e proibição de IA externa persistidos. |
| Hardware IA | Analisar, Benchmark leve, Aplicar recomendações | Diagnóstico e caminho sem modelos acionados; motor de recomendação tem testes próprios. Recomendações não equivalem a velocidade de inferência medida. |
| Benchmark IA | Benchmark modelo, Benchmark todos, Cancelar, Aplicar modo, Exportar relatório | Worker Qt, cancelamento, cache, roteamento e JSON verificados com inferência controlada. Medição real requer Ollama/modelo. |
| Sistema | Atualizar diagnóstico | Coleta local acionada. A detecção depende do ambiente. |
| Configuração inicial | Voltar, Avançar/Concluir, Executar diagnóstico, Testar perfil selecionado | Navegação, coleta, teste sem ativação implícita e conclusão persistida verificados. O perfil passa a ativo somente ao avançar na escolha do assistente inicial. |
| Recuperação | Restaurar selecionado | JSON corrompido restaurado de backup real em pasta temporária; seleção vazia informa o que falta. |
| Suporte | Gerar ZIP de suporte | ZIP real criado e integridade conferida. |
| Editor | Salvar, Pedir à IA, anterior/próximo, fechar aba e busca | Escrita e busca verificadas; revisão exige salvar primeiro. Fechar com alterações exige confirmação. |
| Histórico e auditoria | Seleção de registros | Exibem dados; não possuem uma ação de restaurar checkpoints no diálogo de histórico. |
| Clique direito | Abrir no editor, abrir pasta no Windows, copiar caminho, novo arquivo/pasta, atualizar | Menu, abertura de arquivo e cópia/criação verificados. Abertura do Explorador do Windows está conectada a QDesktopServices; não foi conferida visualmente em uma janela externa. |
| Atualização | Consultar releases | Endpoint configurado; caminhos de sucesso/erro do verificador têm testes. Publicação de release e consulta real autenticada não foram validadas nesta auditoria. |
| Exibir | Explorador, assistente, tela inteira, restaurar disposição | Ações conectadas; visibilidade e persistência verificadas. |

Os 12 atalhos constam do [guia desktop](GUIA-DESKTOP.md). Ctrl+S foi acionado por evento de teclado real; os demais têm ações inventariadas e rotas verificadas. Não houve varredura manual de todas as combinações em todas as versões do Windows.

## Problemas encontrados e corrigidos

1. Botões sem ação e navegação sem comportamento na interface antiga: substituídos por controles conectados e menus.
2. “Buscar anterior” selecionava a ocorrência errada na primeira busca: corrigido; nova consulta também reinicia o índice.
3. Chat apagava a mensagem antes de descobrir que a IA estava offline: o texto agora permanece para nova tentativa.
4. Salvar perfil voltava a seleção para o perfil ativo: seleção do perfil editado preservada.
5. Testar conexão ativava outro perfil como efeito colateral: testa somente o perfil selecionado. A mesma correção foi aplicada ao teste do assistente de primeira configuração.
6. Gerar interface utilizava o roteamento de correções: agora respeita a tarefa `ui`.
7. Gates aprovados continuavam representando uma versão anterior depois de salvar/aplicar/rollback: a validação é invalidada após mudanças.
8. Gates podiam avaliar arquivos antigos enquanto havia edições não salvas: a execução solicita salvar primeiro.
9. Botões Aplicar/Rejeitar/Rollback pareciam disponíveis sem conteúdo: ficam desabilitados com explicação.
10. Benchmark selecionado/aplicação de modo e recuperação podiam retornar sem explicar o motivo: adicionadas mensagens para pré-requisitos ausentes.
11. Fechar benchmark enquanto o QThread trabalhava podia destruir uma thread em execução: agora solicita cancelamento e mantém o diálogo até terminar.
12. Workers recebiam deleteLater somente depois do encerramento da thread: a liberação é agendada enquanto o worker ainda pertence à thread ativa.
13. Caminhos longos mudavam larguras dos cards e apertavam controles: texto elidido, tooltip com caminho completo e política de tamanho corrigida.
14. Indicadores de desempenho/conclusão e atividades fictícios: removidos ou substituídos por eventos/resultados reais.
15. Leitura/salvamento com quebras de linha do Windows e resolução de caminhos curtos da sandbox: corrigidos e cobertos pela suíte.

## Peso morto removido ou separado

- **327 linhas** em sete construtores/helpers antigos da janela foram removidas após substituição pela composição nova.
- O CSS anterior foi substituído por um tema compartilhado; `theme.py` apenas preserva o caminho de importação antigo.
- Imports ligados à construção antiga e o indicador “GPU não medida” foram removidos da janela.
- A interface é montada em `app/ui/main_window.py` (tema em `desktop_theme`) e as operações ficam nos mixins `*_actions.py`. A camada `desktop_shell`/`desktop_components`/`desktop_actions` nunca foi ligada à janela e foi removida; a arte em `app/ui/assets` ficou sem uso.
- Pastas antigas `app/terminal` e `app/widgets` contêm somente scaffolding vazio: não implementam um terminal e não foram apresentadas como funcionalidade. Seu custo de execução é desprezível; não é correto atribuir ganho de desempenho significativo à remoção de arquivos vazios.
- Capturas, testes, relatórios e scripts de validação são material de desenvolvimento. Não são carregados pela interface durante o uso; sua presença no pacote de código-fonte não implica consumo de memória em execução.

## Evidências do fluxo — passos e saúde

1. **Início — OK.** Estado vazio, sem projeto, score real zero e sem afirmação de IA online.

   ![Tela inicial](audit-desktop/01-inicio.png)

2. **Configuração — OK.** Menu acessível; 18 ações locais/condicionais inventariadas.

   ![Menu Config](audit-desktop/02-menu-configuracao.png)

3. **Abrir projeto — OK.** Botão carrega pasta, arquivos e dados do projeto.

   ![Projeto aberto](audit-desktop/03-projeto.png)

4. **Editar e salvar — OK.** Duplo clique abre arquivo; salvar altera o disco e cria checkpoint.

   ![Editor salvo](audit-desktop/04-editor-salvo.png)

5. **Executar gates — OK.** Compilação Python e verificação local aprovadas no projeto temporário; pontuação calculada.

   ![Gates executados](audit-desktop/05-gates.png)

6. **Exportar ZIP — OK.** Arquivo, tamanho e hash reais exibidos.

   ![Exportação](audit-desktop/06-exportacao.png)

7. **IA indisponível — tratamento OK; geração real pendente.** Erro legível, sem alegar resposta de modelo e sem apagar a mensagem.

   ![IA indisponível](audit-desktop/07-ia-indisponivel.png)

Adicionais: [tema claro](audit-desktop/08-tema-claro.png), [janela de 1180 × 720](audit-desktop/09-janela-compacta.png), [inventário JSON](audit-desktop/inventario-controles.json) e [resultado JUnit](audit-desktop/testes.xml).

8. **Configuração inicial — OK nos testes.** Voltar/Avançar, diagnóstico, teste de perfil sem ativação implícita e Concluir foram verificados. [Captura da primeira tela](audit-desktop/10-configuracao-inicial.png).

## Limites e próximos recursos de produto

Não foi validado um `.exe` ou instalador gerado. Não houve publicação no GitHub, teste de conta/API real, ensaio visual do Explorador externo nem certificação de acessibilidade. A suíte emite um aviso de descontinuação do construtor de evento de arrastar usado pelo teste, sem falha de execução.

As próximas capacidades substanciais, caso desejadas, são terminal interativo, navegador para aplicações JavaScript, comparação visual automática, compilação de executáveis integrada e execução assíncrona das chamadas de IA. Atualmente a geração e alguns diagnósticos ainda podem aguardar resposta na interface.

Quanto à acessibilidade: controles nativos, nomes acessíveis, foco e navegação por teclado foram usados; tamanhos mínimos e tema claro foram conferidos visualmente. Leitor de tela, escala de fonte do sistema e conformidade WCAG completa não foram certificados.
