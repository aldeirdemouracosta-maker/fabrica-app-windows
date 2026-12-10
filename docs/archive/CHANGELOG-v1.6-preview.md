# FÁBRICA - APP v1.6 Preview — Políticas, Fallback e Orçamento

## Implementado
- parâmetros por tarefa:
  - temperatura;
  - máximo de tokens;
  - contexto desejado;
  - permissão de API externa;
- fallback opcional por tarefa;
- perfil/modelo de fallback configurável;
- bloqueio explícito de API externa por tarefa;
- orçamento diário opcional em US$;
- preços configuráveis por perfil:
  - entrada por 1M tokens;
  - saída por 1M tokens;
- custo estimado registrado em ledger local;
- auditoria de chamadas de IA;
- auditoria armazena somente metadados, nunca conteúdo do prompt/resposta;
- botão `Políticas IA`;
- botão `Auditoria IA`.

## Importante sobre custos
Quando o backend não fornece contagem real de tokens para a chamada normal,
o custo usa uma estimativa transparente de aproximadamente `caracteres / 4`.
Portanto, o orçamento é uma proteção aproximada, não uma fatura oficial.

## Privacidade
Para qualquer tarefa, é possível desmarcar `API externa`.
Nesse caso o roteador rejeita envio para perfis que exigem chave.

## Fallback
O fallback só ocorre quando explicitamente habilitado para a tarefa.
Não é ativado automaticamente.

## Próximo ciclo
v1.7:
- usar contagem real de tokens quando o provedor retornar `usage`;
- política de dados por projeto;
- perfis “100% Offline”, “Híbrido” e “Cloud”;
- exportar auditoria;
- redaction de segredos antes de prompts;
- confirmação opcional antes de qualquer chamada externa.
