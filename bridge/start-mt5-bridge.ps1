# Start the read-only Tembo MT5 bridge beside your MT5 terminal (Windows).
# Prereq: MT5 terminal installed + logged in (demo first), bridge/.env filled.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
# Load bridge/.env into this session (simple KEY=VALUE lines).
if (Test-Path .env) {
    Get-Content .env | ForEach-Object {
        if ($_ -match '^\s*([^#=]+)=(.*)$') { Set-Item -Path "Env:$($Matches[1].Trim())" -Value $Matches[2] }
    }
}
$py = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) { throw "Bridge venv missing. Run: py -3.12 -m venv .venv; .\.venv\Scripts\python -m pip install -r requirements.txt" }
Write-Host "Tembo MT5 bridge (READ-ONLY) on http://127.0.0.1:8787 - keep MT5 terminal open + logged in."
& $py -m uvicorn mt5_bridge:app --host 127.0.0.1 --port 8787
