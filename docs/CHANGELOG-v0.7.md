# FÁBRICA - APP v0.7 — Editor de Código

## Implementado
- duplo clique no Explorer abre arquivos de texto;
- editor em aba própria;
- fonte monoespaçada;
- realce de sintaxe leve;
- busca anterior/próxima;
- indicador de linha/coluna;
- indicador de arquivo modificado;
- salvamento manual com checkpoint automático;
- bloqueio de binários e arquivos muito grandes;
- botão `Pedir à IA`;
- integração Editor → Agente IA → DIFF;
- `Explicar código` usa o arquivo/seleção atual.

## Segurança
Ao salvar manualmente, o Fábrica App cria checkpoint antes da escrita.
Alterações propostas pela IA continuam passando por DIFF + aprovação.

## Próxima fase sugerida
v0.8:
- abas múltiplas de arquivos;
- fechar aba com aviso de alterações;
- localizar/substituir;
- diagnóstico inline;
- abrir arquivo/linha a partir dos Gates;
- histórico de versões/checkpoints visual.
