# FÁBRICA - APP v1.0 Alpha

## Implementado
- Editor com múltiplas abas.
- Fechar aba com aviso para alterações não salvas.
- Reuso de aba ao abrir o mesmo arquivo.
- Abertura direta em linha/coluna.
- Parser de erros dos Gates.
- Aba PROBLEMAS real.
- Duplo clique no problema abre arquivo e linha.
- Histórico visual de checkpoints.
- Scripts de build Windows com PyInstaller.
- `Fabrica-App.spec`.

## Build Windows
Execute `build_scripts\build_windows.ps1` no Windows. A saída fica em `dist\Fabrica-App\`.

## Observação
O executável Windows deve ser compilado no próprio Windows para usar o bootloader correto do PyInstaller.
