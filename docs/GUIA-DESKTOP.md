# Fábrica App — interface desktop

Execute `INICIAR_FABRICA.bat`. O aplicativo usa Python e PySide6; o pacote entregue contém código-fonte, não um instalador ou executável já compilado.

O painel preserva a composição da imagem fornecida: navegação lateral, cenário central, cards, explorador, área de trabalho e assistente. O uso segue convenções de desktop: janelas nativas, menus de contexto, teclado, arrastar e soltar e divisórias redimensionáveis. Não executa nem emula o sistema Windows XP. O acabamento nativo da moldura depende da versão do Windows; no Windows 11 o aplicativo solicita cantos arredondados e barra de título escura ao DWM.

## Operações

- Abra uma pasta ou importe um ZIP pelos botões centrais; também é possível arrastar uma pasta ou ZIP para a janela.
- Dê duplo clique em um arquivo para editar. Clique direito oferece abrir no editor, abrir pasta no Windows, copiar caminho, criar arquivo/pasta e atualizar.
- Salvar cria um checkpoint. Aplicar DIFF cria uma transação que pode ser desfeita por Rollback.
- Arraste as divisórias para ajustar explorador, área central e assistente. As larguras, visibilidade dos painéis, tema, arquivos abertos e projeto são salvos na sessão.
- Use Config para acessar IA, modelos, orçamento, privacidade, auditoria, hardware, benchmark, recuperação e suporte.
- O tema claro mantém o editor de código escuro para preservar a leitura do realce de sintaxe.

## Atalhos

| Teclas | Ação |
| --- | --- |
| Ctrl+O | Abrir projeto |
| Ctrl+Shift+O | Importar ZIP |
| Ctrl+N | Novo arquivo |
| Ctrl+S | Salvar arquivo atual |
| Ctrl+F | Buscar no arquivo atual |
| Ctrl+R | Atualizar explorador |
| Ctrl+L | Focar a assistente |
| F1 | Ajuda |
| F5 | Executar gates |
| F9 | Mostrar/ocultar explorador |
| F10 | Mostrar/ocultar assistente |
| F11 | Tela inteira |

## O que cada área realmente faz

**Registro** mostra eventos persistentes e saídas de execução. Não é um terminal interativo.

**Conclusão** mostra a porcentagem de gates aprovados sobre o total executado. Não é uma certificação geral do produto. Salvar arquivos, aplicar DIFF ou fazer rollback invalida a pontuação anterior e solicita nova execução.

**Visual Lab / HTML** renderiza HTML estático do editor. Não executa JavaScript, não é um navegador e não realiza comparação visual automática.

**Gerar interface** solicita uma proposta de alteração de código ao perfil/modelo roteado para a tarefa `ui`. É preciso revisar o DIFF e aprová-lo. Não existe um editor visual de arrastar componentes.

**Gerar ZIP portátil** cria um pacote do projeto com SHA-256; não compila automaticamente esse projeto em `.exe`.

**Assistente IA** depende de um provedor configurado. O cabeçalho diz que ele está configurado, sem afirmar conexão ativa. A figura da assistente é estática; as respostas e ações vêm dos serviços de IA.

Veja [a auditoria dos controles](AUDITORIA-CONTROLES.md) para resultados, limitações e itens decorativos.
