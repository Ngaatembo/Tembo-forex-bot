# Start a free Cloudflare Quick Tunnel to the local Tembo frontend (:8080).
# Quick tunnels need no Cloudflare account, but the URL changes on each restart.
# For a permanent URL on your own domain, see SELFHOST.md (named tunnel).
$ErrorActionPreference = "SilentlyContinue"
Set-Location $PSScriptRoot
Get-Process cloudflared -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Sleep 1
Remove-Item tunnel-err.log, tunnel-out.log, tunnel-url.txt -ErrorAction SilentlyContinue
$p = Start-Process -FilePath ".\tools\cloudflared.exe" `
    -ArgumentList "tunnel","--url","http://localhost:8080","--no-autoupdate" `
    -RedirectStandardOutput "tunnel-out.log" -RedirectStandardError "tunnel-err.log" `
    -WindowStyle Hidden -PassThru
$deadline = (Get-Date).AddSeconds(90)
$url = $null
while ((Get-Date) -lt $deadline) {
    Start-Sleep 2
    $log = Get-Content tunnel-err.log -Raw -ErrorAction SilentlyContinue
    if ($log -match "https://[a-z0-9-]+\.trycloudflare\.com") { $url = $Matches[0]; break }
    if ($p.HasExited) { break }
}
if ($url) {
    $url | Set-Content tunnel-url.txt
    # Free forever link-keeper: a Desktop shortcut that always points at the
    # CURRENT public link (quick-tunnel URLs change on restart; the shortcut
    # is rewritten every launch, so double-clicking it always works).
    $desktop = [Environment]::GetFolderPath('Desktop')
    "[InternetShortcut]`r`nURL=$url`r`n" | Set-Content "$desktop\Tembo (public link).url" -Encoding ASCII
    Write-Host "Tembo public link: $url" -ForegroundColor Green
} else {
    Write-Host "Tunnel did not come up. See tunnel-err.log" -ForegroundColor Red
}
