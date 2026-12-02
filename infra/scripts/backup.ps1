<#
.SYNOPSIS
Nightly backup script for Agentic_os_2.0 (Local PostgreSQL 13, Qdrant snapshot, n8n volume).
#>
param(
    [string]$BackupRoot = ".\infra\backups",
    [string]$PgDump = "C:\Program Files\PostgreSQL\13\bin\pg_dump.exe",
    [string]$DbName = "awf",
    [string]$DbUser = "awf"
)

$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$dest = Join-Path $BackupRoot $stamp
New-Item -ItemType Directory -Force -Path $dest | Out-Null

if (Test-Path $PgDump) {
    & $PgDump -U $DbUser -h 127.0.0.1 -F c -f (Join-Path $dest "awf_pg.dump") $DbName
}

try {
    Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:16333/snapshots" -OutFile (Join-Path $dest "qdrant_snapshot.json")
} catch {
    Write-Warning "Qdrant snapshot skipped (container offline)."
}

docker run --rm -v agents_os_20_n8n_data:/data -v "${PWD}\$dest":/backup alpine tar czf /backup/n8n_data.tar.gz -C /data .
Write-Output "Backup saved to $dest"
