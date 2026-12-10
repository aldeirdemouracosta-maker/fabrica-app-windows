# FÁBRICA - APP v1.8 Preview — Hardening

## Implementado
- escrita JSON atômica;
- backup automático `.bak` antes de substituir configurações;
- recuperação automática de JSON corrompido quando há backup válido;
- tela `Recovery`;
- verificação de saúde dos arquivos de configuração;
- cópia de arquivo corrompido para `config/corrupt/` antes da restauração;
- marcador de execução limpa/não limpa;
- aviso após encerramento inesperado;
- camada única para confirmação de chamadas externas em chat/explicação;
- expansão de redaction:
  - GitHub tokens;
  - Google API keys;
  - JWTs;
- hook global de exceções para não engolir falhas silenciosamente.

## Limitações conhecidas
O fluxo estruturado `Agente → proposta JSON → DIFF` ainda não repete automaticamente
uma chamada externa depois da confirmação. Isso foi mantido conservador de propósito,
para evitar executar novamente uma solicitação estruturada sem uma política explícita.
No v1.9 esse fluxo será fechado durante os testes reais de Windows.

## Próxima rodada
v1.9:
- teste real no Windows;
- build PyInstaller;
- instalador Inno Setup;
- Job Objects reais;
- DPI e paths;
- Ollama/LM Studio/llama.cpp;
- confirmação externa integrada também ao Agente estruturado;
- smoke tests do executável instalado.

Depois: v2.0 RC/Stable.
