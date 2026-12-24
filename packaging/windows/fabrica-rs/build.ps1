$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
function Invoke-Checked {
    param([string]$Exe,[string[]]$Params)
    & $Exe @Params
    if ($LASTEXITCODE -ne 0) { throw "$Exe falhou ($LASTEXITCODE)" }
}
Invoke-Checked cargo @('test','--release','--locked')
Invoke-Checked cargo @('build','--release','--locked')
$out = (New-Item -ItemType Directory -Force build).FullName
Copy-Item target/release/fabrica.exe "$out/Fabrica.exe"
Copy-Item README.md $out
Push-Location ../../../fabrica-go
$tmp = New-Item -ItemType Directory -Path (Join-Path ([IO.Path]::GetTempPath()) ([guid]::NewGuid().ToString()))
try {
    $src = (Resolve-Path internal/config/config.go).Path
    $original = [IO.File]::ReadAllText($src)
    $key = 'func Normalize(c Config) Config {'
    if (!$original.Contains($key)) { throw 'Revisar o modo de aprovação em config.go' }
    $override = Join-Path $tmp 'review.go'
    $manifest = Join-Path $tmp 'overlay.json'
    [IO.File]::WriteAllText($override,$original.Replace($key,($key + [Environment]::NewLine + ' c.Level = "sugerir"')))
    $files = @{}
    $files[$src] = $override
    [IO.File]::WriteAllText($manifest,(@{Replace=$files} | ConvertTo-Json))
    Invoke-Checked go @('test','./cmd/ada-tools','./internal/ziputil','./internal/gates')
    Invoke-Checked go @('test',"-overlay=$manifest",'./internal/engine','-run','TestSuggestLevelWaitsForApply')
    Invoke-Checked go @('build','-ldflags','-s -w','-o',"$out/AdaTools.exe",'./cmd/ada-tools')
    Invoke-Checked go @('build',"-overlay=$manifest",'-tags','desktop,production','-ldflags','-H windowsgui -s -w','-o',"$out/Fabrica-Go.exe",'.')
} finally {
    Pop-Location
    Remove-Item -Recurse -Force $tmp.FullName
}
