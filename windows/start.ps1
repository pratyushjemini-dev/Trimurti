# ==============================================================================
# TRIMURTI — Windows Central Brain Launcher
# Runs the unified 24/7 server (FastAPI API + PWA Frontend on Port 8000)
# ==============================================================================

[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$NaradRoot = Split-Path -Parent $ScriptDir
$BackendDir = Join-Path $NaradRoot "backend"
$VenvDir = Join-Path $BackendDir ".venv"
$PythonExe = Join-Path $VenvDir "Scripts\python.exe"

# 1. Check Virtual Environment
if (-not (Test-Path $PythonExe)) {
    Write-Warning "Python environment not found at $PythonExe"
    Write-Host "Running automated installer first..." -ForegroundColor Cyan
    & (Join-Path $ScriptDir "install.ps1")
    if (-not (Test-Path $PythonExe)) {
        Write-Error "Virtual environment could not be established. Exiting."
        exit 1
    }
}

# 2. Network Discovery (LAN & Tailscale)
$LanIP = (Get-NetIPAddress -AddressFamily IPv4 | Where-Object { 
    $_.InterfaceAlias -notmatch "Loopback|vEthernet|WSL|Tailscale" -and $_.IPAddress -notmatch "^169\." 
} | Select-Object -ExpandProperty IPAddress -First 1)
if (-not $LanIP) { $LanIP = "127.0.0.1" }

$TailscaleIP = (Get-NetIPAddress -AddressFamily IPv4 | Where-Object { 
    $_.InterfaceAlias -match "Tailscale" -or $_.IPAddress -match "^100\." 
} | Select-Object -ExpandProperty IPAddress -First 1)

# 3. Check Ollama Daemon
$OllamaRunning = $false
if (Get-Command "ollama" -ErrorAction SilentlyContinue) {
    try {
        $null = Invoke-RestMethod -Uri "http://localhost:11434/api/tags" -Method Get -TimeoutSec 1 -ErrorAction SilentlyContinue
        $OllamaRunning = $true
    } catch {
        Write-Host "[*] Starting background Ollama service..." -ForegroundColor Gray
        Start-Process -FilePath "ollama" -ArgumentList "serve" -WindowStyle Hidden -ErrorAction SilentlyContinue
        Start-Sleep -Seconds 2
        $OllamaRunning = $true
    }
}

# 4. Display Status Banner
Clear-Host
Write-Host @"
===============================================================================
    ████████╗██████╗ ██╗███╗   ███╗██╗   ██╗██████╗ ████████╗██╗
    ╚══██╔══╝██╔══██╗██║████╗ ████║██║   ██║██╔══██╗╚══██╔══╝██║
       ██║   ██████╔╝██║██╔████╔██║██║   ██║██████╔╝   ██║   ██║
       ██║   ██╔══██╗██║██║╚██╔╝██║██║   ██║██╔══██╗   ██║   ██║
       ██║   ██║  ██║██║██║ ╚═╝ ██║╚██████╔╝██║  ██║   ██║   ██║
       ╚═╝   ╚═╝  ╚═╝╚═╝╚═╝     ╚═╝ ╚═════╝ ╚═╝  ╚═╝   ╚═╝   ╚═╝
                    CENTRAL BRAIN SERVER — ONLINE
===============================================================================
"@ -ForegroundColor Cyan

Write-Host "  Role:           CENTRAL_BRAIN (Windows 24/7 Primary Node)" -ForegroundColor White
Write-Host "  Architecture:   Brahma (Intelligence) + Vishnu (Memory) + Shiva (Tools)" -ForegroundColor White
if ($OllamaRunning) {
    Write-Host "  Local AI:       Ollama daemon connected (http://localhost:11434)" -ForegroundColor Green
} else {
    Write-Host "  Local AI:       Ollama not running (Using cloud/fallback routing)" -ForegroundColor Yellow
}
Write-Host "  LoopGuard:      Active (Prevents infinite tool cycles & duplicate calls)" -ForegroundColor Green
Write-Host "  Scheduler:      Active (Background persistent cron/interval worker)" -ForegroundColor Green

Write-Host "`n  ACCESS ENDPOINTS:" -ForegroundColor Yellow
Write-Host "  ---------------------------------------------------------------------" -ForegroundColor Gray
Write-Host "  [Local PC]      http://localhost:8000" -ForegroundColor White
Write-Host "  [Mac / iPad]    http://$LanIP:8000  (Same Wi-Fi network)" -ForegroundColor Cyan
Write-Host "  [iPhone Safari] http://$LanIP:8000  (Tap Share -> Add to Home Screen)" -ForegroundColor Cyan

if ($TailscaleIP) {
    Write-Host "  [Everywhere]    http://$TailscaleIP:8000  (Tailscale Private Mesh)" -ForegroundColor Green
} else {
    Write-Host "  [Everywhere]    Install Tailscale for encrypted zero-config remote access" -ForegroundColor Gray
}
Write-Host "  ---------------------------------------------------------------------" -ForegroundColor Gray
Write-Host "  Press Ctrl+C to safely shut down the Central Brain.`n" -ForegroundColor DarkGray

# 5. Launch Unified Server
$env:PYTHONPATH = $BackendDir
Set-Location -Path $BackendDir

& $PythonExe -m uvicorn app.main:app --host 0.0.0.0 --port 8000
