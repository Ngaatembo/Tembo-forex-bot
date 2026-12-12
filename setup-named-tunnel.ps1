# Named (permanent) Cloudflare Tunnel for Tembo — run AFTER `cloudflared tunnel login` succeeds.
# Usage: .\setup-named-tunnel.ps1 -Hostname tembo.yourdomain.com
# Requires: a domain added to YOUR Cloudflare account (workers.dev cannot be a tunnel hostname).
param([Parameter(Mandatory=$true)][string]$Hostname)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$cf = ".\tools\cloudflared.exe"
& $cf tunnel create tembo-home
$cfg = @"
tunnel: tembo-home
credentials-file: $env:USERPROFILE\.cloudflared\<tunnel-id>.json
ingress:
  - hostname: $Hostname
    service: http://localhost:8080
  - service: http_status:404
"@
# cloudflared prints the real tunnel id; patch it into the config below.
Write-Host "Tunnel created. Now:"
Write-Host "  1. Edit tunnel-named.yml: replace <tunnel-id> with the id printed above."
Write-Host "  2. $cf tunnel route dns tembo-home $Hostname"
Write-Host "  3. $cf tunnel --config tunnel-named.yml run tembo-home"
Write-Host "Static frontend on Cloudflare Workers can also point here permanently: https://$Hostname"
$cfg | Set-Content tunnel-named.yml
