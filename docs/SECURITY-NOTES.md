# Segurança — FÁBRICA - APP 2.0

## O que o programa faz
- usa `shell=False` para execuções controladas;
- cria cópia temporária do projeto para Gates;
- limita tempo de execução;
- permite cancelamento;
- tenta controlar árvore de processos;
- usa Windows Job Objects quando disponível;
- armazena API Key via keyring;
- mantém redaction de segredos antes de chamadas externas;
- mantém auditoria sem conteúdo do prompt/resposta;
- usa escrita JSON atômica e backup `.bak`.

## O que o programa NÃO afirma fazer
- não é antivírus;
- não substitui Windows Sandbox;
- não possui AppContainer;
- não bloqueia rede no nível do SO;
- regex de redaction não garante detectar todos os segredos;
- estimativa de custo de API pode não coincidir com a cobrança oficial.

## Recomendação
Projetos não confiáveis devem ser testados em ambiente isolado adicional,
como Windows Sandbox, VM ou máquina dedicada.
