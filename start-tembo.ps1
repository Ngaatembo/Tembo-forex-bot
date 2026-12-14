# Tembo best-experience launcher: Docker stack + public Cloudflare tunnel.
$ErrorActionPreference = "SilentlyContinue"
Set-Location $PSScriptRoot
if (-not (docker info 2>$null)) {
    Start-Process "C:\Program Files\Docker\Docker\Docker Desktop.exe"
    $deadline = (Get-Date).AddMinutes(4)
    while ((Get-Date) -lt $deadline -and -not (docker info 2>$null)) { Start-Sleep 5 }
}
docker compose --env-file .env.selfhost -f docker-compose.yml up -d | Out-Null
# Wait until the backend answers, then bring up the public tunnel.
$deadline = (Get-Date).AddSeconds(120)
while ((Get-Date) -lt $deadline) {
    try { if ((curl.exe -s --max-time 5 http://localhost:8000/health) -match '"status":"ok"') { break } } catch {}
    Start-Sleep 4
}
& .\start-tunnel.ps1
# MT5 terminal first: the bridge can only mirror a running, logged-in terminal.
$mt5 = "C:\Program Files\MetaTrader 5\terminal64.exe"
if ((Test-Path $mt5) -and -not (Get-Process terminal64 -ErrorAction SilentlyContinue)) {
    Start-Process -FilePath $mt5 -WorkingDirectory "C:\Program Files\MetaTrader 5"
    $mt5deadline = (Get-Date).AddSeconds(60)
    while ((Get-Date) -lt $mt5deadline -and -not (Get-Process terminal64 -ErrorAction SilentlyContinue)) { Start-Sleep 2 }
    Start-Sleep 12
}
# MT5 bridge (read-only, beside the MT5 terminal) — best-effort, never blocks Tembo.
if (Test-Path "bridge\.venv\Scripts\python.exe") {
    Start-Process powershell -ArgumentList "-ExecutionPolicy","Bypass","-File","bridge\start-mt5-bridge.ps1" `
        -WorkingDirectory "$PSScriptRoot" -WindowStyle Hidden `
        -RedirectStandardOutput "bridge-out.log" -RedirectStandardError "bridge-err.log"
    Write-Host "MT5 bridge starting beside your MT5 terminal (open MT5 + log in, then check the MT5 page)."
}
$url = (Get-Content tunnel-url.txt -ErrorAction SilentlyContinue)
Write-Host ""
Write-Host "TEMBO IS LIVE" -ForegroundColor Green
Write-Host "  Anywhere (internet):  $url"
Write-Host "  This PC:              http://localhost:8080"
Write-Host "  Phone on home Wi-Fi:  http://192.168.1.129:8080"
