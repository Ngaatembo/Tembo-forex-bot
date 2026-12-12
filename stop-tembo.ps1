Get-Process cloudflared -ErrorAction SilentlyContinue | Stop-Process -Force
docker compose --env-file .env.selfhost -f docker-compose.yml down
Write-Host "Tembo stopped (database volume kept)."
