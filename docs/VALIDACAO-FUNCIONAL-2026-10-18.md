# Correções e validação funcional — 18/10/2026

Este documento registra a primeira rodada de correções. A interface desktop e a auditoria mais recente, com 152 testes, estão em [AUDITORIA-CONTROLES.md](AUDITORIA-CONTROLES.md).

Para executar no Windows, abra `INICIAR_FABRICA.bat` na raiz do projeto. É necessário Python 3.10 ou superior. Na primeira execução, o script prepara um ambiente virtual e instala as dependências se estiverem ausentes; essa instalação exige internet.

## Alterações

- Navegação lateral conectada a projetos, editor, DIFF, gates, configurações e diagnóstico.
- Tema alternável, ajuda com o guia do usuário e botão de envio do chat.
- Barra superior com rolagem horizontal para permitir acesso às ações em janelas menores.
- Visual Lab com prévia de HTML do editor usando QTextBrowser. A prévia é estática, sem execução de JavaScript.
- Conclusão calculada a partir dos resultados dos gates; remoção de atividades e resultados fictícios.
- Correção da resolução de caminhos curtos do Windows na sandbox: a cópia temporária e o diretório de trabalho agora usam caminhos resolvidos antes da checagem de contenção.
- Editor normaliza quebras de linha internamente e mantém o padrão original ao salvar; título da aba atualizado depois do salvamento.
- Troca de projeto limpa propostas, transações, abas e resultados do projeto anterior.
- Confirmação para descartar edições não salvas ao fechar, trocar de projeto, aplicar DIFF ou fazer rollback.
- Troca de projeto bloqueada durante gates; fechamento solicita cancelamento e aguarda a finalização antes de permitir sair.
- Abas abertas recarregadas após aplicar DIFF e rollback.
- Verificação de disponibilidade de IA usa o provedor da tarefa correta. O chat usa o coordenador de confirmação para APIs externas.
- Remoção das consultas de rede a cada atualização da telemetria. O cabeçalho indica que o provedor está configurado; a conexão é verificada em IA / APIs e ao solicitar uma operação.
- Consulta de atualizações configurada para releases do repositório; falhas são informadas sem afirmar que a versão está atualizada.
- Mensagens de importação e exportação com quebras de linha corretas.

## Validação executada

Ambiente: Windows, Python 3.12, PySide6 6.12, pytest 8.4.

Comando: `.venv\Scripts\python.exe -m pytest -q`

Resultado final: **125 testes aprovados em 30,04 segundos**.

Os testes adicionais acionam os sinais dos botões da janela principal e dos diálogos de IA, roteamento, histórico, sistema, hardware, benchmark, políticas, auditoria, privacidade, recuperação, suporte e ajuda. Janelas de confirmação e seleção de arquivo são controladas pelos testes. Projetos e configurações são temporários.

Também foram executados fluxos reais de importação ZIP, edição e salvamento, exportação ZIP, troca de projeto, aplicação de proposta, rollback e gates em QThread. A suíte existente verifica timeout, cancelamento, contenção de caminhos, políticas de privacidade e outros módulos.

Uma captura da janela em 1600 × 920 foi gerada e inspecionada com fontes do Windows. Para repetir: `.venv\Scripts\python.exe validation\capture_ui.py captura.png`.

## Limites da validação e entrega

- Não houve chamada real de geração para Ollama, LM Studio ou API paga. Esses fluxos dependem de um servidor/modelo disponível ou de credenciais configuradas pelo usuário. Os testes controlam as respostas de descoberta e disponibilidade.
- As chamadas de geração e alguns diagnósticos ainda são síncronos e podem aguardar a resposta do provedor.
- A prévia HTML não substitui um navegador para aplicações web com JavaScript.
- Não foi gerado nem validado um executável PyInstaller ou instalador Inno Setup nesta entrega.
- As alterações estão na cópia local e no pacote de código. Não foram enviadas ao GitHub: o CLI não está autenticado e o conector retornou 404 para o repositório.
