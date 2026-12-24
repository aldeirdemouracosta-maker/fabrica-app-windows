
param(
    [switch]$BuildExe,
    [switch]$BuildInstaller,
    [switch]$SkipBackendTests
)

$ErrorActionPreference = "Continue"
# Scripts ficam em packaging\windows\<pasta>; a raiz do repositório está 3 níveis acima.
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..\..\..")).Path
$Pack = Join-Path $Root "packaging\windows"
$Stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$Out = Join-Path $Pack "validation\reports\$Stamp"
New-Item -ItemType Directory -Force -Path $Out | Out-Null

function Write-Section($name) {
    "`n===== $name =====" | Tee-Object -FilePath (Join-Path $Out "validation.log") -Append
}

function Run-Cmd($label, [scriptblock]$cmd) {
    Write-Section $label
    try {
        & $cmd 2>&1 | Tee-Object -FilePath (Join-Path $Out "validation.log") -Append
        $code = $LASTEXITCODE
        if ($null -eq $code) { $code = 0 }
        $status = "PASS"
        if ($code -ne 0) { $status = "FAIL" }
        return [pscustomobject]@{ Name=$label; Status=$status; ExitCode=$code }
    } catch {
        $_ | Out-String | Tee-Object -FilePath (Join-Path $Out "validation.log") -Append
        return [pscustomobject]@{ Name=$label; Status="FAIL"; ExitCode=1 }
    }
}

$results = @()

Write-Section "SYSTEM"
Get-ComputerInfo | Select-Object WindowsProductName, WindowsVersion, OsBuildNumber, OsArchitecture |
    Format-List | Tee-Object -FilePath (Join-Path $Out "validation.log") -Append

Write-Section "CPU"
Get-CimInstance Win32_Processor |
    Select-Object Name, NumberOfCores, NumberOfLogicalProcessors |
    Format-List | Tee-Object -FilePath (Join-Path $Out "validation.log") -Append

Write-Section "RAM"
Get-CimInstance Win32_ComputerSystem |
    Select-Object @{n="RAM_GB";e={[math]::Round($_.TotalPhysicalMemory/1GB,2)}} |
    Format-List | Tee-Object -FilePath (Join-Path $Out "validation.log") -Append

Write-Section "GPU"
Get-CimInstance Win32_VideoController |
    Select-Object Name, DriverVersion, @{n="VRAM_MB";e={[math]::Round($_.AdapterRAM/1MB)}} |
    Format-Table -AutoSize | Tee-Object -FilePath (Join-Path $Out "validation.log") -Append

$results += Run-Cmd "PYTHON VALIDATOR" {
    Set-Location $Root
    python packaging\windows\validate_windows.py
}

$results += Run-Cmd "PYTEST" {
    Set-Location $Root
    python -m pytest -q tests
}

$results += Run-Cmd "RELEASE SMOKE" {
    Set-Location $Root
    python packaging\windows\release_smoke.py
}

if (-not $SkipBackendTests) {
    Write-Section "OLLAMA"
    if (Get-Command ollama -ErrorAction SilentlyContinue) {
        ollama --version 2>&1 | Tee-Object -FilePath (Join-Path $Out "validation.log") -Append
        try {
            Invoke-RestMethod -Uri "http://127.0.0.1:11434/api/tags" -TimeoutSec 3 |
                ConvertTo-Json -Depth 6 |
                Out-File -Encoding utf8 (Join-Path $Out "ollama-tags.json")
            $results += [pscustomobject]@{Name="OLLAMA API";Status="PASS";ExitCode=0}
        } catch {
            $_ | Out-String | Tee-Object -FilePath (Join-Path $Out "validation.log") -Append
            $results += [pscustomobject]@{Name="OLLAMA API";Status="WARN";ExitCode=0}
        }
    } else {
        "Ollama não encontrado." | Tee-Object -FilePath (Join-Path $Out "validation.log") -Append
        $results += [pscustomobject]@{Name="OLLAMA";Status="WARN";ExitCode=0}
    }

    Write-Section "LM STUDIO"
    if (Get-Command lms -ErrorAction SilentlyContinue) {
        lms --version 2>&1 | Tee-Object -FilePath (Join-Path $Out "validation.log") -Append
    } else {
        "LM Studio CLI não encontrado." | Tee-Object -FilePath (Join-Path $Out "validation.log") -Append
    }

    Write-Section "LLAMA.CPP"
    if (Get-Command llama-server -ErrorAction SilentlyContinue) {
        "llama-server encontrado." | Tee-Object -FilePath (Join-Path $Out "validation.log") -Append
    } else {
        "llama-server não encontrado." | Tee-Object -FilePath (Join-Path $Out "validation.log") -Append
    }

    Write-Section "VULKAN"
    if (Get-Command vulkaninfo -ErrorAction SilentlyContinue) {
        vulkaninfo --summary 2>&1 | Tee-Object -FilePath (Join-Path $Out "validation.log") -Append
    } elseif (Test-Path "$env:WINDIR\System32\vulkan-1.dll") {
        "vulkan-1.dll encontrada." | Tee-Object -FilePath (Join-Path $Out "validation.log") -Append
    } else {
        "Vulkan não detectado." | Tee-Object -FilePath (Join-Path $Out "validation.log") -Append
    }
}

Write-Section "WINDOWS JOB OBJECTS"
$results += Run-Cmd "WINDOWS JOB OBJECTS" {
    Set-Location $Root
    python -c "from app.sandbox.windows_job import WindowsJobObject; j=WindowsJobObject(memory_limit_mb=64); j.close(); print('PASS')"
}

if ($BuildExe) {
    $results += Run-Cmd "BUILD EXE" {
        Set-Location $Root
        powershell -ExecutionPolicy Bypass -File ".\packaging\windows\build_scripts\build_windows.ps1"
    }
}

if ($BuildInstaller) {
    $results += Run-Cmd "BUILD INSTALLER" {
        Set-Location $Root
        powershell -ExecutionPolicy Bypass -File ".\packaging\windows\build_scripts\build_installer.ps1"
    }
}

$results | ConvertTo-Json -Depth 5 | Out-File -Encoding utf8 (Join-Path $Out "results.json")

$failCount = @($results | Where-Object {$_.Status -eq "FAIL"}).Count
$warnCount = @($results | Where-Object {$_.Status -eq "WARN"}).Count

[pscustomobject]@{
    GeneratedAt = (Get-Date).ToString("s")
    Failures = $failCount
    Warnings = $warnCount
    ReportFolder = $Out
} | ConvertTo-Json | Out-File -Encoding utf8 (Join-Path $Out "summary.json")

$zip = "$Out.zip"
Compress-Archive -Path "$Out\*" -DestinationPath $zip -Force

Write-Host ""
Write-Host "============================================"
Write-Host " FABRICA APP - VALIDACAO CONCLUIDA"
Write-Host " Falhas: $failCount"
Write-Host " Avisos: $warnCount"
Write-Host " Relatorio ZIP: $zip"
Write-Host "============================================"

if ($failCount -gt 0) { exit 1 } else { exit 0 }
