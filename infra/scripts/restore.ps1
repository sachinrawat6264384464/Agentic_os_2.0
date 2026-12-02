<#
.SYNOPSIS
Restore drill script for Agentic_os_2.0 from a backup directory.
#>
param(
    [Parameter(Mandatory = $true)]
    [string]$BackupDir,
    [string]$PgRestore = "C:\Program Files\PostgreSQL\13\bin\pg_restore.exe",
    [string]$DbName = "awf",
    [string]$DbUser = "awf"
)

$pgDumpFile = Join-Path $BackupDir "awf_pg.dump"
if ((Test-Path $PgRestore) -and (Test-Path $pgDumpFile)) {
    & $PgRestore -U $DbUser -h 127.0.0.1 -d $DbName --clean --if-exists $pgDumpFile
}

$n8nTar = Join-Path $BackupDir "n8n_data.tar.gz"
if (Test-Path $n8nTar) {
    docker run --rm -v agents_os_20_n8n_data:/data -v "${PWD}\$BackupDir":/backup alpine sh -c "rm -rf /data/* && tar xzf /backup/n8n_data.tar.gz -C /data"
}
Write-Output "Restore drill completed from $BackupDir"
