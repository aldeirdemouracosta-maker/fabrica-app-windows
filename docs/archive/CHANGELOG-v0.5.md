# FÁBRICA - APP v0.5 — Execução Segura Windows (camada de processo)

## Implementado
- cópia temporária do projeto para execução de gates;
- `shell=False`;
- ambiente reduzido;
- timeout;
- encerramento da árvore de processos com `psutil`;
- isolamento do projeto original durante os gates;
- flags de processo específicas do Windows quando disponíveis;
- integração dos Gates com o SandboxRunner;
- painel Sandbox agora informa capacidades reais.

## Importante
Esta versão NÃO afirma bloqueio de rede.
Ainda não usamos AppContainer, Windows Sandbox ou regra de firewall por processo.

O nível atual é:
`temporary-copy + process-tree control`

## Benefício prático
Um gate que altere arquivos durante sua execução trabalha sobre a cópia temporária,
não sobre o projeto original. Ao final a cópia é descartada.

## Próximo passo
v0.6:
- Job Objects no Windows;
- limite real de memória/CPU;
- cancelamento manual;
- executor persistente;
- política opcional de firewall/AppContainer quando suportada;
- build/release em ambiente temporário.
