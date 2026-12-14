# Tembo bridge watchdog: if the MT5 bridge health check fails twice in a
# row, restart it beside the MT5 terminal. Runs every 5 minutes via the
# "Tembo Bridge Watchdog" scheduled task. Logs to bridge-watchdog.log.
$ErrorActionPreference = "SilentlyContinue"
Set-Location $PSScriptRoot
$log = "bridge-watchdog.log"

function Log($msg) {
    "$(Get-Date -Format o) $msg" | Out-File -Append -Encoding utf8 $log
}

$token = $null
if (Test-Path "bridge\.env") {
    Get-Content "bridge\.env" | ForEach-Object {
        if ($_ -match '^\s*MT5_BRIDGE_TOKEN=(.*)$') { $token = $Matches[1].Trim() }
    }
}
if (-not $token) { Log "no bridge token found; cannot check health"; exit 1 }

function Test-Health {
    try {
        $r = Invoke-RestMethod -Uri "http://127.0.0.1:8787/health" `
            -Headers @{ Authorization = "Bearer $token" } -TimeoutSec 10
        return ($r.status -eq "ok" -and $r.terminal_connected -eq $true)
    } catch {
        return $false
    }
}

if (Test-Health) { exit 0 }

Log "health check failed (1st); retrying in 20s"
Start-Sleep 20
if (Test-Health) { Log "recovered on retry; no restart needed"; exit 0 }

Log "health check failed (2nd); restarting bridge"
Get-CimInstance Win32_Process |
    Where-Object { $_.CommandLine -like '*uvicorn mt5_bridge*' -and $_.Name -like 'python*' } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Start-Sleep 2
Start-Process powershell -ArgumentList "-ExecutionPolicy","Bypass","-File","bridge\start-mt5-bridge.ps1" `
    -WorkingDirectory "$PSScriptRoot" -WindowStyle Hidden `
    -RedirectStandardOutput "bridge-out.log" -RedirectStandardError "bridge-err.log"
Start-Sleep 12
if (Test-Health) { Log "bridge restarted OK" } else { Log "bridge STILL unhealthy after restart; check bridge-err.log" }
