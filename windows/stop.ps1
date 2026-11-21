# ==============================================================================
# TRIMURTI — Windows Central Brain Stopper
# Gracefully stops the TRIMURTI server and background workers
# ==============================================================================

[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

Write-Host "[*] Finding TRIMURTI processes..." -ForegroundColor Cyan

$StoppedCount = 0

# Check process on port 8000
try {
    $PortConnections = Get-NetTCPConnection -LocalPort 8000 -ErrorAction SilentlyContinue
    if ($PortConnections) {
        $Pids = $PortConnections | Select-Object -ExpandProperty OwningProcess -Unique
        foreach ($ProcessId in $Pids) {
            try {
                $Proc = Get-Process -Id $ProcessId -ErrorAction SilentlyContinue
                if ($Proc) {
                    Write-Host "    Stopping process $($Proc.ProcessName) (PID: $ProcessId) on port 8000..." -ForegroundColor Yellow
                    Stop-Process -Id $ProcessId -Force
                    $StoppedCount++
                }
            } catch {
                Write-Warning "Could not stop PID $ProcessId: $_"
            }
        }
    }
} catch {
    # Fallback to process matching
}

# Also search for python processes running uvicorn app.main:app
$PythonProcs = Get-CimInstance Win32_Process | Where-Object { 
    $_.CommandLine -match "uvicorn" -and $_.CommandLine -match "app\.main:app" 
}

foreach ($P in $PythonProcs) {
    try {
        Write-Host "    Stopping TRIMURTI worker (PID: $($P.ProcessId))..." -ForegroundColor Yellow
        Stop-Process -Id $P.ProcessId -Force -ErrorAction SilentlyContinue
        $StoppedCount++
    } catch {}
}

if ($StoppedCount -gt 0) {
    Write-Host "[+] Successfully stopped $StoppedCount TRIMURTI process(es)." -ForegroundColor Green
} else {
    Write-Host "[i] No active TRIMURTI processes were detected on port 8000." -ForegroundColor Gray
}
