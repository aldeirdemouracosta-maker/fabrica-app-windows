
$ErrorActionPreference = "Continue"
# Scripts ficam em packaging\windows\<pasta>; a raiz do repositório está 3 níveis acima.
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..\..\..")).Path
$Pack = Join-Path $Root "packaging\windows"
$Out = Join-Path $Pack "validation\environment.txt"
New-Item -ItemType Directory -Force -Path (Split-Path $Out) | Out-Null

"FÁBRICA APP - WINDOWS ENVIRONMENT" | Out-File $Out
"Generated: $(Get-Date -Format s)" | Out-File $Out -Append
"" | Out-File $Out -Append

"=== WINDOWS ===" | Out-File $Out -Append
Get-ComputerInfo | Select-Object WindowsProductName,WindowsVersion,OsBuildNumber,OsArchitecture |
    Format-List | Out-String | Out-File $Out -Append

"=== CPU ===" | Out-File $Out -Append
Get-CimInstance Win32_Processor | Select-Object Name,NumberOfCores,NumberOfLogicalProcessors |
    Format-List | Out-String | Out-File $Out -Append

"=== RAM ===" | Out-File $Out -Append
Get-CimInstance Win32_ComputerSystem |
    Select-Object @{n="RAM_GB";e={[math]::Round($_.TotalPhysicalMemory/1GB,2)}} |
    Format-List | Out-String | Out-File $Out -Append

"=== GPU ===" | Out-File $Out -Append
Get-CimInstance Win32_VideoController |
    Select-Object Name,DriverVersion,@{n="VRAM_MB";e={[math]::Round($_.AdapterRAM/1MB)}} |
    Format-Table -AutoSize | Out-String | Out-File $Out -Append

"=== COMMANDS ===" | Out-File $Out -Append
foreach ($cmd in @("python","git","ollama","lms","llama-server","vulkaninfo")) {
    $found = Get-Command $cmd -ErrorAction SilentlyContinue
    "$cmd => $($found.Source)" | Out-File $Out -Append
}

Write-Host "Relatório salvo em $Out"
