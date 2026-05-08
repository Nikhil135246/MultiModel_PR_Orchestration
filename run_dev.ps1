# run_dev.ps1 (Root)
# Launches two terminals for the backend: one for the app, one for ngrok
# Usage: .\run_dev.ps1

$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$BackendPath = Join-Path $ProjectRoot "backend"

function Stop-StaleProcessByPort {
	param(
		[int]$Port
	)

	$listeners = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
	if (-not $listeners) {
		return
	}

	$processIds = $listeners | Select-Object -ExpandProperty OwningProcess -Unique
	foreach ($processId in $processIds) {
		Stop-Process -Id $processId -Force -ErrorAction SilentlyContinue
	}
}

function Stop-StaleNgrokProcess {
	$ngrokProcesses = Get-Process ngrok -ErrorAction SilentlyContinue
	foreach ($process in $ngrokProcesses) {
		Stop-Process -Id $process.Id -Force -ErrorAction SilentlyContinue
	}
}

Stop-StaleNgrokProcess
Stop-StaleProcessByPort -Port 8000

Write-Host "Starting PR Code Reviewer Dev Environment..." -ForegroundColor Green
Write-Host ""

# Terminal 1: Activate venv and run app
Write-Host ">> Opening Terminal 1 (FastAPI App)..." -ForegroundColor Cyan
$AppCommand = @"
cd "$BackendPath"
& ".\mm_agent_py311\Scripts\Activate.ps1"
python main.py
pause
"@

Start-Process powershell -ArgumentList @("-NoExit", "-Command", $AppCommand)

# Wait a moment to avoid terminal overlap
Start-Sleep -Seconds 2

# Terminal 2: Run ngrok
Write-Host ">> Opening Terminal 2 (ngrok)..." -ForegroundColor Cyan
$NgrokCommand = @"
cd "$BackendPath"
ngrok http 8000
pause
"@

Start-Process powershell -ArgumentList @("-NoExit", "-Command", $NgrokCommand)


Write-Host ""
Write-Host "Done! Both terminals launched." -ForegroundColor Green
Write-Host ""
Write-Host "Terminal 1: FastAPI app running on http://0.0.0.0:8000" -ForegroundColor Yellow
Write-Host "Terminal 2: ngrok forwarding to your local server" -ForegroundColor Yellow
Write-Host ""
Write-Host "Next steps:" -ForegroundColor Magenta
Write-Host "  1. Copy the ngrok HTTPS URL from Terminal 2" -ForegroundColor Gray
Write-Host "  2. Go to your GitHub repo -> Settings -> Webhooks -> Add webhook" -ForegroundColor Gray
Write-Host "  3. Paste URL + /webhook as Payload URL" -ForegroundColor Gray
Write-Host "  4. Set Secret to your GITHUB_WEBHOOK_SECRET from backend/.env" -ForegroundColor Gray
Write-Host "  5. Create a PR to test" -ForegroundColor Gray
Write-Host ""
