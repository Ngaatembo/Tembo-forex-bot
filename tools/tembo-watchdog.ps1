# Tembo link watchdog.
#
# Cloudflare Quick Tunnels are free but ephemeral: the server can drop one
# ("Tunnel not found") and the public URL stops resolving. This script is
# meant to run every few minutes from Task Scheduler: if the current link is
# not answering (200/401), it makes sure the local stack is up and starts a
# fresh tunnel (which rewrites tunnel-url.txt and the Desktop shortcut).
$ErrorActionPreference = "SilentlyContinue"
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root

$urlFile = Join-Path $root "tunnel-url.txt"
$url = if (Test-Path $urlFile) { (Get-Content $urlFile -Raw).Trim() } else { $null }

$reachable = $false
if ($url) {
    $code = & curl.exe -s -o NUL -w "%{http_code}" --max-time 20 $url
    if ("$code" -match "^(200|401)$") { $reachable = $true }
}

if (-not $reachable) {
    & docker compose --env-file .env.selfhost -f docker-compose.yml up -d | Out-Null
    & (Join-Path $root "start-tunnel.ps1")
}
