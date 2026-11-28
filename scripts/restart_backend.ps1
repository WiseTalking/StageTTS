# Restart backend: kill the whole process tree (uv venv launcher + interpreter), then start one instance.
# Usage: powershell -NoProfile -ExecutionPolicy Bypass -File scripts\restart_backend.ps1

$ErrorActionPreference = 'SilentlyContinue'
$root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $root

Write-Host '[1/3] kill existing backend processes (tree)'
$targets = Get-CimInstance Win32_Process |
    Where-Object { $_.CommandLine -match 'uvicorn(\.exe)? .*backend\.main:app|uvicorn backend\.main:app' }
foreach ($proc in $targets) {
    & taskkill /PID $proc.ProcessId /T /F | Out-Null
    Write-Host ("  killed {0}" -f $proc.ProcessId)
}
Start-Sleep -Seconds 2

Write-Host '[2/3] reclaim TTS workers still holding ports'
& .\.venv_backend\Scripts\python.exe scripts\reclaim.py --apply | Select-Object -Last 3

Write-Host '[3/3] start backend'
Start-Process -FilePath "$root\.venv_backend\Scripts\python.exe" `
    -ArgumentList '-m','uvicorn','backend.main:app','--host','127.0.0.1','--port','8000' `
    -WorkingDirectory $root -WindowStyle Hidden `
    -RedirectStandardOutput 'D:\work\main_backend.out.log' `
    -RedirectStandardError 'D:\work\main_backend.err.log'

Start-Sleep -Seconds 15
try {
    $status = (Invoke-WebRequest -Uri 'http://127.0.0.1:8000/api/health' -UseBasicParsing -TimeoutSec 10).StatusCode
    Write-Host ("backend health: {0}" -f $status)
} catch {
    Write-Host 'backend DOWN'
    Get-Content 'D:\work\main_backend.err.log' -Tail 10
}
