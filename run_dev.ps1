# run_dev.ps1
# Launches the FastAPI backend and ngrok in separate terminals.
# Usage: .\run_dev.ps1

$ProjectRoot  = Split-Path -Parent $MyInvocation.MyCommand.Path
$BackendPath  = Join-Path $ProjectRoot "backend"
$EnvFile      = Join-Path $BackendPath ".env"
$VenvActivate = Join-Path $BackendPath "mm_agent_py311\Scripts\Activate.ps1"
$VenvPip      = Join-Path $BackendPath "mm_agent_py311\Scripts\pip.exe"

# ----------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------

function Stop-StaleProcessByPort {
    [CmdletBinding(SupportsShouldProcess)]
    param([int]$Port)
    $listeners = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
    if (-not $listeners) { return }
    $listeners | Select-Object -ExpandProperty OwningProcess -Unique |
        ForEach-Object {
            if ($PSCmdlet.ShouldProcess("PID $_", "Stop process listening on port $Port")) {
                Stop-Process -Id $_ -Force -ErrorAction SilentlyContinue
            }
        }
}

function Stop-StaleNgrokProcess {
    [CmdletBinding(SupportsShouldProcess)]
    param()
    Get-Process ngrok -ErrorAction SilentlyContinue |
        ForEach-Object {
            if ($PSCmdlet.ShouldProcess("PID $($_.Id)", "Stop ngrok process")) {
                Stop-Process -Id $_.Id -Force -ErrorAction SilentlyContinue
            }
        }
}

function Read-EnvValue {
    param([string]$Key)
    if (-not (Test-Path $EnvFile)) { return "" }
    $line = Get-Content $EnvFile |
        Where-Object { $_ -match "^\s*${Key}\s*=" } |
        Select-Object -First 1
    if ($line) { return ($line -split "=", 2)[1].Trim() }
    return ""
}

# ----------------------------------------------------------------
# Pre-flight
# ----------------------------------------------------------------

Write-Host ""
Write-Host "============================================================" -ForegroundColor DarkCyan
Write-Host "  Multi-Model PR Code Reviewer - Dev Launcher" -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor DarkCyan
Write-Host ""

if (-not (Test-Path $EnvFile)) {
    Write-Host "  [WARN] backend/.env not found. Copy .env.example first." -ForegroundColor Yellow
} else {
    Write-Host "  .env          : found" -ForegroundColor Green

    # GitHub keys
    $gh1        = Read-EnvValue "GITHUB_TOKEN_1"
    $gh2        = Read-EnvValue "GITHUB_TOKEN_2"
    $ghFallback = Read-EnvValue "GITHUB_TOKEN"
    $ghCount    = @($gh1, $gh2) | Where-Object { $_ -ne "" } | Measure-Object | Select-Object -ExpandProperty Count
    if ($ghCount -eq 0 -and $ghFallback -ne "") { $ghCount = 1 }
    $ghColor = if ($ghCount -gt 0) { "Green" } else { "Red" }
    Write-Host "  GitHub keys   : $ghCount configured" -ForegroundColor $ghColor

    # GitHub models
    $ghModels = Read-EnvValue "GITHUB_MODELS"
    if ($ghModels -eq "") { $ghModels = "gpt-4o, gpt-4o-mini (defaults)" }
    Write-Host "  GitHub models : $ghModels" -ForegroundColor Cyan

    # NVIDIA keys
    $nv1     = Read-EnvValue "NVIDIA_API_KEY_1"
    $nv2     = Read-EnvValue "NVIDIA_API_KEY_2"
    $nvCount = @($nv1, $nv2) | Where-Object { $_ -ne "" } | Measure-Object | Select-Object -ExpandProperty Count
    $nvColor = if ($nvCount -gt 0) { "Green" } else { "Yellow" }
    Write-Host "  NVIDIA keys   : $nvCount configured" -ForegroundColor $nvColor

    # NVIDIA models
    $nvModels = Read-EnvValue "NVIDIA_MODELS"
    if ($nvModels -ne "") {
        Write-Host "  NVIDIA models : $nvModels" -ForegroundColor Cyan
    }
}

Write-Host ""

# venv check
if (-not (Test-Path $VenvActivate)) {
    Write-Host "  [ERROR] venv not found at mm_agent_py311\. Run setup first." -ForegroundColor Red
    exit 1
}

# httpx auto-install
if (Test-Path $VenvPip) {
    $null = & $VenvPip show httpx 2>&1
    if ($LASTEXITCODE -ne 0) {
        Write-Host "  [INFO] httpx not found - installing..." -ForegroundColor Yellow
        & $VenvPip install "httpx>=0.27.0" --quiet
        if ($LASTEXITCODE -eq 0) {
            Write-Host "  [INFO] httpx installed OK." -ForegroundColor Green
        } else {
            Write-Host "  [WARN] httpx install failed. App may error on start." -ForegroundColor Yellow
        }
    }
} else {
    Write-Host "  [ERROR] pip not found at $VenvPip. Check venv setup." -ForegroundColor Red
}

# Kill stale processes
Stop-StaleNgrokProcess
Stop-StaleProcessByPort -Port 8000

# ----------------------------------------------------------------
# Launch terminals
# ----------------------------------------------------------------

Write-Host ""
Write-Host "  >> Opening Terminal 1 (FastAPI on port 8000)..." -ForegroundColor Cyan

$AppCmd = "cd `"$BackendPath`"; & `"$VenvActivate`"; python main.py; pause"
Start-Process powershell -ArgumentList "-NoExit", "-Command", $AppCmd

Start-Sleep -Seconds 2

Write-Host "  >> Opening Terminal 2 (ngrok)..." -ForegroundColor Cyan

$NgrokCmd = "cd `"$BackendPath`"; ngrok http 8000; pause"
Start-Process powershell -ArgumentList "-NoExit", "-Command", $NgrokCmd

# ----------------------------------------------------------------
# Summary
# ----------------------------------------------------------------

Write-Host ""
Write-Host "============================================================" -ForegroundColor DarkCyan
Write-Host "  Both terminals launched." -ForegroundColor Green
Write-Host "============================================================" -ForegroundColor DarkCyan
Write-Host ""
Write-Host "  App     : http://localhost:8000" -ForegroundColor Yellow
Write-Host "  Health  : http://localhost:8000/health   (providers + circuits)" -ForegroundColor Yellow
Write-Host "  Metrics : http://localhost:8000/metrics  (token usage, latency)" -ForegroundColor Yellow
Write-Host ""
Write-Host "  Next steps:" -ForegroundColor Magenta
Write-Host "    1. Copy the ngrok HTTPS URL from Terminal 2" -ForegroundColor Gray
Write-Host "    2. GitHub repo -> Settings -> Webhooks -> Add webhook" -ForegroundColor Gray
Write-Host "    3. Payload URL : <ngrok-url>/webhook" -ForegroundColor Gray
Write-Host "    4. Secret      : GITHUB_WEBHOOK_SECRET from backend/.env" -ForegroundColor Gray
Write-Host "    5. Open a PR to test" -ForegroundColor Gray
Write-Host ""
