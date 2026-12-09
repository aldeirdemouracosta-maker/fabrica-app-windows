---
name: plan
description: Planeja antes de editar, em tarefas que mexem em vários arquivos ou têm risco de quebrar algo. Use quando o pedido não for óbvio ou mexer em mais de um arquivo; pule em correção trivial de uma linha ou pergunta só de leitura.
---
# Planejar antes de mexer

1. **Entenda o pedido**: reescreva o objetivo em 1–2 frases e anote as restrições (estilo do projeto, não quebrar o que já funciona).
2. **Pesquise só o necessário**: use o MAPA DO CÓDIGO e `read_file` nos arquivos que importam. Não leia o projeto inteiro.
3. **Monte o plano** (curto):
   - Objetivo
   - Arquivos a mudar (com o motivo de cada um)
   - Passos numerados
   - Riscos
   - Como validar (quais testes/comandos)
4. **Só então edite**, um passo de cada vez. Prefira mudanças pequenas e verificáveis.
5. **Valide** com `run_gates` depois das edições; se quebrar, corrija antes de terminar.

No finish, resuma o que foi feito e o resultado dos testes. Se faltar contexto, leia o arquivo antes de supor — não invente.
