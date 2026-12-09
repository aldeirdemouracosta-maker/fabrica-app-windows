# assets/icon.ico

Ícone do Fabrica.exe. `resource_windows_amd64.syso`, na raiz do módulo, é o
recurso Windows já compilado a partir deste ícone (via `llvm-windres`); o
`go build` para `windows/amd64` inclui esse `.syso` automaticamente — não
precisa rodar nada manual. Pra trocar o ícone: gere um novo `icon.ico`,
depois recompile o `.syso` com algo como:

    windres -i icon.rc -o ../resource_windows_amd64.syso -O coff --target=pe-x86-64

onde `icon.rc` é `1 ICON "icon.ico"`.
