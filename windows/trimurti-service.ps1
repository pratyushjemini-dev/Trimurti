<#
.SYNOPSIS
    Register, unregister, or inspect the TRIMURTI Windows 24/7 background service.

.DESCRIPTION
    Registers a per-user Scheduled Task named "TRIMURTI-Brain" that automatically
    starts the TRIMURTI Central Brain at user logon, restarts on failure, and keeps
    the unified server running 24/7 in the background without needing an open terminal.

    Subcommands:
      install   — Register or update the background task
      uninstall — Remove the background task
      start     — Start the background task now
      stop      — Stop the running background task
      status    — Check status and last run result

    Usage:
      powershell -ExecutionPolicy Bypass -File trimurti-service.ps1 install
      powershell -ExecutionPolicy Bypass -File trimurti-service.ps1 status
      powershell -ExecutionPolicy Bypass -File trimurti-service.ps1 start
      powershell -ExecutionPolicy Bypass -File trimurti-service.ps1 stop
      powershell -ExecutionPolicy Bypass -File trimurti-service.ps1 uninstall
#>

[CmdletBinding()]
param(
    [Parameter(Position = 0)]
    [ValidateSet('install', 'uninstall', 'start', 'stop', 'status')]
    [string] $Command = 'status'
)

[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$ErrorActionPreference = 'Stop'
$TaskName = 'TRIMURTI-Brain'

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$NaradRoot = Split-Path -Parent $ScriptDir
$BackendDir = Join-Path $NaradRoot "backend"
$VenvDir = Join-Path $BackendDir ".venv"
$PythonExe = Join-Path $VenvDir "Scripts\python.exe"

function Show-Status {
    $task = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    if (-not $task) {
        Write-Host "[-] Scheduled Task '$TaskName' is NOT installed." -ForegroundColor Yellow
        Write-Host "    Run 'powershell -File trimurti-service.ps1 install' to register it." -ForegroundColor Gray
        return
    }

    $info = Get-ScheduledTaskInfo -TaskName $TaskName -ErrorAction SilentlyContinue
    Write-Host "[+] Task:        $TaskName" -ForegroundColor Cyan
    Write-Host "    State:       $($task.State)" -ForegroundColor Green
    Write-Host "    Last Run:    $($info.LastRunTime)" -ForegroundColor White
    Write-Host "    Last Result: $($info.LastTaskResult)" -ForegroundColor White
    Write-Host "    Next Run:    $($info.NextRunTime)" -ForegroundColor White
}

function Install-Service {
    if (-not (Test-Path $PythonExe)) {
        Write-Error "Virtual environment not found at $PythonExe. Run install.ps1 first."
        exit 1
    }

    $existing = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    if ($existing) {
        Write-Host "[*] Updating existing Scheduled Task '$TaskName'..." -ForegroundColor Cyan
        Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
    } else {
        Write-Host "[*] Registering new Scheduled Task '$TaskName'..." -ForegroundColor Cyan
    }

    $Action = New-ScheduledTaskAction `
        -Execute $PythonExe `
        -Argument "-m uvicorn app.main:app --host 0.0.0.0 --port 8000" `
        -WorkingDirectory $BackendDir

    $Trigger = New-ScheduledTaskTrigger -AtLogOn
    $Principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Highest

    $Settings = New-ScheduledTaskSettingsSet `
        -AllowStartIfOnBatteries `
        -DontStopIfGoingOnBatteries `
        -ExecutionTimeLimit ([System.TimeSpan]::Zero) `
        -RestartCount 5 `
        -RestartInterval (New-TimeSpan -Minutes 1)

    Register-ScheduledTask `
        -TaskName $TaskName `
        -Action $Action `
        -Trigger $Trigger `
        -Principal $Principal `
        -Settings $Settings `
        -Description "TRIMURTI Unified Personal AI Brain (24/7 Central Server)" | Out-Null

    Write-Host "[+] Successfully registered Scheduled Task '$TaskName'!" -ForegroundColor Green
    Write-Host "    TRIMURTI will automatically launch whenever you log into Windows." -ForegroundColor White
    Write-Host "    To start it right now, run: powershell -File trimurti-service.ps1 start" -ForegroundColor Cyan
}

function Uninstall-Service {
    $existing = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    if ($existing) {
        Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
        Write-Host "[+] Scheduled Task '$TaskName' removed successfully." -ForegroundColor Green
    } else {
        Write-Host "[i] Scheduled Task '$TaskName' is not registered." -ForegroundColor Gray
    }
}

function Start-ServiceNow {
    $existing = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    if (-not $existing) {
        Write-Error "Task '$TaskName' is not installed. Run 'install' first."
        exit 1
    }
    Start-ScheduledTask -TaskName $TaskName
    Start-Sleep -Seconds 2
    Show-Status
}

function Stop-ServiceNow {
    $existing = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    if ($existing) {
        Stop-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    }
    & (Join-Path $ScriptDir "stop.ps1")
}

switch ($Command) {
    'install'   { Install-Service }
    'uninstall' { Uninstall-Service }
    'start'     { Start-ServiceNow }
    'stop'      { Stop-ServiceNow }
    'status'    { Show-Status }
}
