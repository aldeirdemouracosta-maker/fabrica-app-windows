---
name: corrigir-seguranca
description: Audita a segurança do projeto com o Strix, corrige as falhas encontradas (as mais graves primeiro), audita de novo e mostra o que foi corrigido, o que persiste e o que é novo. Use quando pedirem "corrija as falhas de segurança", "audite e conserte" ou "deixe isso mais seguro". Precisa da ferramenta Strix ligada nos Ajustes.
---
# Auditar, corrigir e conferir (Strix)

Só vale para o projeto aberto aqui (ou um endereço local dele). Cada auditoria gasta tokens do modelo e leva minutos: não repita sem necessidade.

1. **Confira o ambiente.** Chame `Strix.verificar_strix`. Se faltar o Strix, o Docker ou o modelo, pare e diga ao usuário o que falta (Ajustes → Ferramentas → Auditoria de segurança). Se as ferramentas `Strix.*` nem existirem, a ferramenta está desligada: diga isso e siga só a skill `auditar-seguranca` (revisão manual do código).
2. **Audite antes.** Chame `Strix.auditar_seguranca` com `alvo` = a pasta do projeto, modo `quick`. Anote a linha "Pasta da execução" (é o ANTES). Se a auditoria não terminar, pare e conte o erro: isso NÃO quer dizer que está seguro.
3. **Priorize.** Trate no máximo as 5 falhas mais graves desta rodada (crítica → alta → média). Falhas baixas/informativas só se forem triviais.
4. **Corrija uma por vez.** Para cada falha: `Strix.ler_relatorio_strix` com a `pasta` e o `id` para ver a prova (onde e como); localize o código com `search`/`read_file`; faça a menor mudança que fecha a causa (validar entrada, consulta parametrizada, escapar saída, checar permissão, tirar segredo do código). Se der, acrescente um teste que reproduz a falha e passa depois da correção. Rode `run_gates` a cada correção; se quebrar, desfaça aquela mudança e siga.
5. **Não "corrija" escondendo.** Nunca desligue a checagem, apague o teste, afrouxe a validação, adicione exceção só para o teste passar, nem mexa em arquivos fora do projeto. Se a correção exigir decisão do usuário (trocar de biblioteca, mudar o contrato de uma API, rotacionar uma chave já vazada), NÃO invente: deixe na lista "para o usuário decidir".
6. **Audite depois.** Rode `Strix.auditar_seguranca` de novo no mesmo alvo e modo (é o DEPOIS) e chame `Strix.comparar_auditorias` com `antes` e `depois`.
7. **Uma segunda rodada, no máximo.** Se ainda restarem falhas graves que você consegue corrigir, repita os passos 3–6 uma vez. Depois disso pare, mesmo que sobrem falhas.
8. **No finish**, entregue: a tabela do comparar (corrigidas / ainda presentes / novas), o que mudou em cada arquivo, o que ficou para o usuário decidir e o custo informado ("Status da execução"). Nunca diga "o programa está seguro": diga só o que a auditoria cobriu e o que ela achou.
