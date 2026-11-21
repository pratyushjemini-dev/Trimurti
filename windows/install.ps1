# ==============================================================================
# TRIMURTI — Automated Windows Brain Installer
# Architecture: Windows is the 24/7 Central Server (Brahma, Vishnu, Shiva, Narad)
# ==============================================================================

[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$ErrorActionPreference = "Stop"

Write-Host @"
===============================================================================
    ████████╗██████╗ ██╗███╗   ███╗██╗   ██╗██████╗ ████████╗██╗
    ╚══██╔══╝██╔══██╗██║████╗ ████║██║   ██║██╔══██╗╚══██╔══╝██║
       ██║   ██████╔╝██║██╔████╔██║██║   ██║██████╔╝   ██║   ██║
       ██║   ██╔══██╗██║██║╚██╔╝██║██║   ██║██╔══██╗   ██║   ██║
       ██║   ██║  ██║██║██║ ╚═╝ ██║╚██████╔╝██║  ██║   ██║   ██║
       ╚═╝   ╚═╝  ╚═╝╚═╝╚═╝     ╚═╝ ╚═════╝ ╚═╝  ╚═╝   ╚═╝   ╚═╝
                    CENTRAL BRAIN INSTALLER (WINDOWS)
===============================================================================
"@ -ForegroundColor Cyan

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$NaradRoot = Split-Path -Parent $ScriptDir
$BackendDir = Join-Path $NaradRoot "backend"
$FrontendDir = Join-Path $NaradRoot "frontend"

Write-Host "[*] Repository root: $NaradRoot" -ForegroundColor Gray
Write-Host "[*] Backend directory: $BackendDir" -ForegroundColor Gray

# ------------------------------------------------------------------------------
# 1. Hardware Inspection & Resource Profile
# ------------------------------------------------------------------------------
Write-Host "`n[1/6] Inspecting Hardware Profile..." -ForegroundColor Yellow

$TotalRamGB = [math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB, 1)
$CpuCores = (Get-CimInstance Win32_Processor).NumberOfLogicalProcessors
$OsName = (Get-CimInstance Win32_OperatingSystem).Caption

Write-Host "    OS: $OsName" -ForegroundColor White
Write-Host "    CPU Cores: $CpuCores" -ForegroundColor White
Write-Host "    Total RAM: $TotalRamGB GB" -ForegroundColor White

if ($TotalRamGB -lt 8.0) {
    $ResourceProfile = "low"
    $RecommendedModel = "qwen2.5:1.5b"
    Write-Host "    --> Hardware profile: LOW RESOURCE (Older laptop detected: < 8GB RAM)" -ForegroundColor Magenta
    Write-Host "    --> Optimizing for sub-2GB memory footprint (Model: $RecommendedModel)" -ForegroundColor Magenta
} elseif ($TotalRamGB -lt 16.0) {
    $ResourceProfile = "standard"
    $RecommendedModel = "qwen2.5:3b"
    Write-Host "    --> Hardware profile: STANDARD (8-16 GB RAM)" -ForegroundColor Green
    Write-Host "    --> Default local model: $RecommendedModel" -ForegroundColor Green
} else {
    $ResourceProfile = "high"
    $RecommendedModel = "qwen2.5:7b"
    Write-Host "    --> Hardware profile: HIGH PERFORMANCE (16+ GB RAM)" -ForegroundColor Green
    Write-Host "    --> Default local model: $RecommendedModel" -ForegroundColor Green
}

# ------------------------------------------------------------------------------
# 2. Python Environment Check
# ------------------------------------------------------------------------------
Write-Host "`n[2/6] Verifying Python Environment..." -ForegroundColor Yellow

$PythonCmd = $null
if (Get-Command "python" -ErrorAction SilentlyContinue) {
    $PyVer = python --version 2>&1
    if ($PyVer -match "Python 3\.(1[0-3]|[0-9])") {
        $PythonCmd = "python"
        Write-Host "    Found Python: $PyVer" -ForegroundColor Green
    }
}

if (-not $PythonCmd -and (Get-Command "py" -ErrorAction SilentlyContinue)) {
    $PyVer = py -3.12 --version 2>&1
    if ($LASTEXITCODE -eq 0) {
        $PythonCmd = "py -3.12"
        Write-Host "    Found Python Launcher: $PyVer" -ForegroundColor Green
    } else {
        $PyVer = py -3 --version 2>&1
        if ($LASTEXITCODE -eq 0) {
            $PythonCmd = "py -3"
            Write-Host "    Found Python Launcher: $PyVer" -ForegroundColor Green
        }
    }
}

if (-not $PythonCmd) {
    Write-Warning "Python 3.10 - 3.12 was not detected in PATH!"
    Write-Host "    Installing Python via winget..." -ForegroundColor Cyan
    if (Get-Command "winget" -ErrorAction SilentlyContinue) {
        winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
        $env:Path = [System.Environment]::GetEnvironmentVariable("Path","Machine") + ";" + [System.Environment]::GetEnvironmentVariable("Path","User")
        $PythonCmd = "python"
    } else {
        Write-Error "Please install Python 3.10, 3.11, or 3.12 from https://python.org and re-run this script."
        exit 1
    }
}

# ------------------------------------------------------------------------------
# 3. Virtual Environment & Dependencies
# ------------------------------------------------------------------------------
Write-Host "`n[3/6] Setting Up Python Virtual Environment..." -ForegroundColor Yellow

$VenvDir = Join-Path $BackendDir ".venv"
$VenvPython = Join-Path $VenvDir "Scripts\python.exe"
$VenvPip = Join-Path $VenvDir "Scripts\pip.exe"

if (-not (Test-Path $VenvPython)) {
    Write-Host "    Creating virtualenv at: $VenvDir" -ForegroundColor White
    Invoke-Expression "$PythonCmd -m venv `"$VenvDir`""
} else {
    Write-Host "    Existing virtualenv found at: $VenvDir" -ForegroundColor Green
}

Write-Host "    Upgrading pip & installing dependencies..." -ForegroundColor White
& $VenvPython -m pip install --upgrade pip setuptools wheel --quiet

$ReqFile = Join-Path $BackendDir "requirements.txt"
if (Test-Path $ReqFile) {
    & $VenvPip install -r $ReqFile --quiet
} else {
    & $VenvPip install fastapi uvicorn[standard] sqlalchemy aiosqlite pydantic pydantic-settings httpx pillow psutil pyyaml python-dotenv colorama --quiet
}

# Install backend in editable mode
$PyProject = Join-Path $BackendDir "pyproject.toml"
if (Test-Path $PyProject) {
    & $VenvPip install -e $BackendDir --no-deps --quiet
}

Write-Host "    Dependencies installed successfully." -ForegroundColor Green

# ------------------------------------------------------------------------------
# 4. Configuration (.env) Generation
# ------------------------------------------------------------------------------
Write-Host "`n[4/6] Configuring TRIMURTI Central Brain Environment..." -ForegroundColor Yellow

$EnvFile = Join-Path $BackendDir ".env"
$EnvExample = Join-Path $BackendDir ".env.example"

if (-not (Test-Path $EnvFile)) {
    Write-Host "    Creating customized .env file for $ResourceProfile profile..." -ForegroundColor White
    $EnvContent = @"
# ==============================================================================
# TRIMURTI CENTRAL BRAIN CONFIGURATION (WINDOWS SERVER)
# ==============================================================================
TRIMURTI_ROLE=CENTRAL_BRAIN
TRIMURTI_RESOURCE_PROFILE=$ResourceProfile
HOST=0.0.0.0
PORT=8000
DEBUG=False

# Database
DATABASE_URL=sqlite+aiosqlite:///narad.db

# Intelligence & Model Routing
DEFAULT_MODEL_FAST=ollama/$RecommendedModel
DEFAULT_MODEL_SMART=ollama/$RecommendedModel
DEFAULT_EMBED_MODEL=ollama/nomic-embed-text
OLLAMA_BASE_URL=http://localhost:11434

# Cloud Fallbacks (Optional - Free tier API keys can be added here)
GROQ_API_KEY=
GEMINI_API_KEY=
NVIDIA_NIM_API_KEY=
OPENROUTER_API_KEY=

# Smrti Memory & Vector Storage
MEMORY_VECTOR_ENABLED=True
CHROMA_PERSIST_DIR=./data/chroma
MEMORY_SUMMARY_THRESHOLD=20

# Shiva Execution Engine (Windows Native Tools)
ENABLE_COMPUTER_CONTROL=True
ENABLE_BROWSER_CONTROL=True
ENABLE_POWERSHELL_TOOL=True
SAFE_DIRECTORY_ALLOWLIST=C:\Users

# Vani Voice Engine
VOICE_ENGINE=edge_tts
VOICE_DEFAULT_SPEAKER=en-US-ChristopherNeural
VOICE_RATE=+0%
VOICE_VOLUME=+0%
VOICE_STT_ENGINE=web_speech

# Device Mesh & Network
PAIRING_SECRET=$(New-Guid | Select-Object -ExpandProperty Guid)
ALLOW_LAN_DISCOVERY=True
"@
    Set-Content -Path $EnvFile -Value $EnvContent -Encoding UTF8
    Write-Host "    Created $EnvFile" -ForegroundColor Green
} else {
    Write-Host "    Existing .env found. Preserving your custom settings." -ForegroundColor Green
}

# ------------------------------------------------------------------------------
# 5. Local Ollama AI Setup
# ------------------------------------------------------------------------------
Write-Host "`n[5/6] Checking Local AI Inference Engine (Ollama)..." -ForegroundColor Yellow

if (Get-Command "ollama" -ErrorAction SilentlyContinue) {
    Write-Host "    Ollama is installed." -ForegroundColor Green
    try {
        $Response = Invoke-RestMethod -Uri "http://localhost:11434/api/tags" -Method Get -TimeoutSec 2 -ErrorAction SilentlyContinue
        Write-Host "    Ollama service is actively running on port 11434." -ForegroundColor Green
        
        Write-Host "    Checking/Pulling recommended model ($RecommendedModel)..." -ForegroundColor Cyan
        ollama pull $RecommendedModel
        ollama pull nomic-embed-text
    } catch {
        Write-Host "    Ollama service is installed but not running. Start Ollama and run:" -ForegroundColor Yellow
        Write-Host "    ollama pull $RecommendedModel" -ForegroundColor White
        Write-Host "    ollama pull nomic-embed-text" -ForegroundColor White
    }
} else {
    Write-Host "    Ollama is not installed yet." -ForegroundColor Yellow
    Write-Host "    Install Ollama for 100% free offline local AI from: https://ollama.ai" -ForegroundColor Cyan
    Write-Host "    (Or add a free Groq API key in $EnvFile to run in the cloud with zero RAM usage)" -ForegroundColor Gray
}

# ------------------------------------------------------------------------------
# 6. Windows Firewall Access (LAN Access for Mac & iPhone)
# ------------------------------------------------------------------------------
Write-Host "`n[6/6] Checking Windows Firewall for LAN Access..." -ForegroundColor Yellow

$RuleName = "TRIMURTI AI Server"
$ExistingRule = Get-NetFirewallRule -DisplayName $RuleName -ErrorAction SilentlyContinue

if (-not $ExistingRule) {
    Write-Host "    Configuring inbound firewall rule for Port 8000..." -ForegroundColor White
    try {
        New-NetFirewallRule -DisplayName $RuleName -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8000 -ErrorAction Stop | Out-Null
        Write-Host "    Firewall rule created successfully! Mac and iPhone can now connect over Wi-Fi." -ForegroundColor Green
    } catch {
        Write-Host "    Could not auto-add firewall rule (requires Administrator privileges)." -ForegroundColor Yellow
        Write-Host "    To allow access from Mac and iPhone, run this command in Administrator PowerShell:" -ForegroundColor Gray
        Write-Host "    netsh advfirewall firewall add rule name=`"TRIMURTI`" dir=in action=allow protocol=TCP localport=8000" -ForegroundColor Cyan
    }
} else {
    Write-Host "    Firewall rule already active." -ForegroundColor Green
}

# ------------------------------------------------------------------------------
# Finish & Instructions
# ------------------------------------------------------------------------------
$LocalIP = (Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.InterfaceAlias -notmatch "Loopback|vEthernet|WSL" -and $_.IPAddress -notmatch "^169\." } | Select-Object -ExpandProperty IPAddress -First 1)

Write-Host @"

===============================================================================
    TRIMURTI CENTRAL BRAIN INSTALLED SUCCESSFULLY!
===============================================================================

Your Windows laptop is now configured as the primary 24/7 AI Brain:
  * Brahma (Intelligence & Reasoning): Ready
  * Vishnu (Smrti Memory & Task Continuity): Ready
  * Shiva (Windows Tools & Execution): Ready
  * Narad Orchestrator & Single-Process Server: Ready

HOW TO START TRIMURTI:
  1. Quick Start: Run .\windows\start.ps1 (or double-click windows\start.bat)
  2. Local Access: Open http://localhost:8000 on this PC
  3. Mac / iPhone Access: Open http://$LocalIP:8000 on the same Wi-Fi
  4. Auto-Start Service: Run .\windows\trimurti-service.ps1 to keep it running 24/7

Enjoy your sovereign personal AI operating system!
===============================================================================
"@ -ForegroundColor Cyan
