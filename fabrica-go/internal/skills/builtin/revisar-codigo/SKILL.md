---
name: revisar-codigo
description: Revisa o código ou as mudanças recentes procurando bugs reais, casos esquecidos e erros de lógica, e corrige os que encontrar. Use quando pedirem revisão, "procure bugs" ou "confira o código".
---
# Revisar código

1. Descubra o que revisar: os arquivos citados no pedido ou, se nada foi citado, rode `git diff HEAD~1` (run_command) para ver a última mudança; sem git, leia os arquivos principais do mapa do código.
2. Leia cada arquivo inteiro antes de julgar.
3. Procure, nesta ordem: erros que quebram (exceções, índices fora do limite, nulos), lógica errada (condição invertida, limite trocado), casos esquecidos (lista vazia, arquivo inexistente, entrada inválida), vazamentos (arquivos/conexões não fechados).
4. Para cada problema real: explique em uma linha onde e por quê, corrija com edit_file e rode run_gates.
5. Não mude estilo nem renomeie sem motivo. Não invente problema: se não achou nada, diga isso no finish.
