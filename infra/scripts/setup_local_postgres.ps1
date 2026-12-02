<#
.SYNOPSIS
Creates the `awf` database and `awf` / `awf_ro` roles in local PostgreSQL 13.
Run from repo root:
  powershell -ExecutionPolicy Bypass -File infra/scripts/setup_local_postgres.ps1
#>
param(
    [string]$PostgresBin = "C:\Program Files\PostgreSQL\13\bin\psql.exe",
    [string]$SuperUser = "postgres",
    [string]$AwfPassword = "",
    [string]$RoPassword = ""
)

if (-not (Test-Path $PostgresBin)) {
    Write-Error "psql.exe not found at $PostgresBin. Pass -PostgresBin with the correct path."
    exit 1
}

if ([string]::IsNullOrWhiteSpace($AwfPassword)) {
    $sec = Read-Host "Enter password for DB role 'awf'" -AsSecureString
    $AwfPassword = [Runtime.InteropServices.Marshal]::PtrToStringAuto(
        [Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec)
    )
}
if ([string]::IsNullOrWhiteSpace($RoPassword)) {
    $secRo = Read-Host "Enter password for read-only DB role 'awf_ro'" -AsSecureString
    $RoPassword = [Runtime.InteropServices.Marshal]::PtrToStringAuto(
        [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secRo)
    )
}

$sqlTemplate = Get-Content "infra/postgres/init_awf.sql" -Raw
$sqlPrepared = $sqlTemplate.Replace("CHANGE_ME_AWF_PASS", $AwfPassword).Replace("CHANGE_ME_RO_PASS", $RoPassword)
$tempSql = Join-Path $env:TEMP "awf_init_temp.sql"
Set-Content -Path $tempSql -Value $sqlPrepared -Encoding UTF8

try {
    & $PostgresBin -U $SuperUser -h 127.0.0.1 -f $tempSql
    if ($LASTEXITCODE -ne 0) {
        Write-Error "PostgreSQL setup failed with exit code $LASTEXITCODE"
        exit $LASTEXITCODE
    }
    Write-Output "Local PostgreSQL database 'awf' and roles ('awf', 'awf_ro') are ready."
}
finally {
    if (Test-Path $tempSql) { Remove-Item $tempSql -Force }
}
