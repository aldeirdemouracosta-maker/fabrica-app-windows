# FÁBRICA - APP v1.7 Preview — Modos Globais e Privacidade

## Implementado
- modo global `100% Offline`;
- modo global `Híbrido`;
- modo global `Cloud`;
- confirmação opcional antes de chamadas externas;
- política de privacidade por projeto;
- bloqueio de IA externa por projeto;
- redaction de possíveis segredos antes de envio externo;
- padrões para:
  - chaves `sk-...`;
  - `api_key=...`;
  - tokens genéricos;
  - Bearer tokens;
  - AWS access keys;
  - blocos de private key;
- botão `Privacidade`;
- botão `Privacidade Projeto`;
- confirmação interativa para chat/explicação de código quando necessário.

## Regras
- `100% Offline` bloqueia perfis externos.
- política da tarefa continua valendo;
- política do projeto pode bloquear cloud;
- o fallback não ignora privacidade;
- redaction é aplicada antes de chamada externa quando habilitada.

## Limite
Redaction por regex reduz risco, mas não garante detectar todo tipo de segredo.

## Quantas rodadas faltam?
Estimativa para uma versão estável utilizável no Windows:
- v1.8: hardening + integração completa da confirmação externa em todos os fluxos;
- v1.9: testes reais Windows, instalador, DPI, paths, Job Objects, build;
- v2.0 RC/Stable: correções finais, documentação e pacote de distribuição.

Ou seja: aproximadamente 3 rodadas principais após esta.
