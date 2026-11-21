# ==============================================================================
# TRIMURTI — Windows Central Brain Backup Utility
# Safely archives SQLite database, Smrti memories, vector store, and config
# ==============================================================================

[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$NaradRoot = Split-Path -Parent $ScriptDir
$BackendDir = Join-Path $NaradRoot "backend"
$BackupRootDir = Join-Path $NaradRoot "backups"

$Timestamp = Get-Date -Format "yyyyMMdd_HHmmss"
$BackupDir = Join-Path $BackupRootDir "trimurti_backup_$Timestamp"

Write-Host "[*] Creating TRIMURTI backup in: $BackupDir" -ForegroundColor Cyan

if (-not (Test-Path $BackupDir)) {
    New-Item -ItemType Directory -Path $BackupDir -Force | Out-Null
}

$ItemsToBackup = @(
    (Join-Path $BackendDir "narad.db"),
    (Join-Path $BackendDir ".env"),
    (Join-Path $BackendDir "data")
)

$BackedUpCount = 0

foreach ($Item in $ItemsToBackup) {
    if (Test-Path $Item) {
        $ItemName = Split-Path -Leaf $Item
        $Dest = Join-Path $BackupDir $ItemName
        Write-Host "    Backing up $ItemName..." -ForegroundColor White
        Copy-Item -Path $Item -Destination $Dest -Recurse -Force
        $BackedUpCount++
    }
}

Write-Host "[+] Backup completed successfully! ($BackedUpCount items preserved in $BackupDir)" -ForegroundColor Green
