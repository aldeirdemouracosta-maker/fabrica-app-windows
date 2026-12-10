# FÁBRICA - APP v1.1 Preview

## Implementado
- logs persistentes diários em `logs/`;
- restauração da última sessão;
- reabertura do último projeto;
- reabertura dos arquivos que estavam no editor;
- restauração do tamanho da janela;
- suporte melhor a High DPI;
- infraestrutura de verificação de atualização;
- botão Atualização;
- script Inno Setup;
- script `build_installer.ps1`;
- preparação para instalador Windows x64.

## Observações
A atualização nesta Preview é apenas consultiva. Não há download/instalação automática.
Isso evita alterar o programa sem confirmação explícita.

## Build
Aplicação:
`build_scripts\build_windows.ps1`

Instalador:
`build_scripts\build_installer.ps1`

## Próximo ciclo
- ícone final;
- tema e escala refinados;
- primeira rodada de testes em máquina Windows real;
- assinatura opcional;
- AppContainer/rede opcional;
- telemetria local de desempenho sem envio de dados.
