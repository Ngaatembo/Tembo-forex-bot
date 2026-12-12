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
$url = (Get-Content tunnel-url.txt -ErrorAction SilentlyContinue)
Write-Host ""
Write-Host "TEMBO IS LIVE" -ForegroundColor Green
Write-Host "  Anywhere (internet):  $url"
Write-Host "  This PC:              http://localhost:8080"
Write-Host "  Phone on home Wi-Fi:  http://192.168.1.129:8080"
