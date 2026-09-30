# Assinatura digital OPCIONAL do executável e do instalador.
#
# Sem certificado, não faz nada (o build continua normal; o Windows só mostra o aviso
# "O Windows protegeu o computador" na primeira execução).
#
# Para ativar, em GitHub > Settings > Secrets and variables > Actions, crie:
#   WINDOWS_CERT_PFX       -> o certificado .pfx em base64
#                             (PowerShell: [Convert]::ToBase64String([IO.File]::ReadAllBytes("cert.pfx")) | Set-Clipboard)
#   WINDOWS_CERT_PASSWORD  -> a senha do .pfx
param([Parameter(Mandatory = $true)][string[]]$Files)

$ErrorActionPreference = "Stop"
if (-not $env:WINDOWS_CERT_PFX) {
    Write-Host "Assinatura digital: nenhum certificado configurado (opcional) - pulando."
    exit 0
}

$signtool = Get-ChildItem "${env:ProgramFiles(x86)}\Windows Kits\10\bin\*\x64\signtool.exe" |
    Sort-Object FullName -Descending | Select-Object -First 1
if (-not $signtool) { throw "signtool.exe não encontrado (Windows SDK)." }

$pfx = Join-Path $env:RUNNER_TEMP "assinatura.pfx"
[IO.File]::WriteAllBytes($pfx, [Convert]::FromBase64String($env:WINDOWS_CERT_PFX))
try {
    foreach ($pattern in $Files) {
        foreach ($f in Get-ChildItem $pattern) {
            & $signtool.FullName sign /f $pfx /p $env:WINDOWS_CERT_PASSWORD /fd SHA256 `
                /tr http://timestamp.digicert.com /td SHA256 /d "Fábrica App" $f.FullName
            if ($LASTEXITCODE -ne 0) { throw "Falha ao assinar $($f.Name)" }
            Write-Host "Assinado: $($f.Name)"
        }
    }
}
finally {
    Remove-Item $pfx -Force -ErrorAction SilentlyContinue
}
