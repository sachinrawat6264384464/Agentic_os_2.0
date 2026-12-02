<#
.SYNOPSIS
Phase P0 host verification check: Ollama, Local PostgreSQL, Redis, Qdrant, n8n, Backend /health.
#>
$ErrorActionPreference = "Continue"

Write-Output "=== 1. Checking Host Ollama (11434) ==="
try {
    $tags = Invoke-RestMethod -Uri "http://127.0.0.1:11434/api/tags" -TimeoutSec 5
    Write-Output ("Ollama OK. Models loaded: " + ($tags.models.name -join ", "))
} catch {
    Write-Warning "Ollama not reachable on http://127.0.0.1:11434. Start Ollama app and pull: ollama pull qwen2.5:3b; ollama pull nomic-embed-text"
}

Write-Output "`n=== 2. Checking Local PostgreSQL (5432) ==="
$pgTest = Test-NetConnection -ComputerName 127.0.0.1 -Port 5432 -WarningAction SilentlyContinue
if ($pgTest.TcpTestSucceeded) {
    Write-Output "PostgreSQL port 5432 is listening."
} else {
    Write-Warning "PostgreSQL port 5432 not reachable. Start postgresql-x64-13 service."
}

Write-Output "`n=== 3. Checking Docker Services (Redis:16379, Qdrant:16333, n8n:15678) ==="
foreach ($svc in @(@{Name="Redis";Port=16379}, @{Name="Qdrant";Port=16333}, @{Name="n8n";Port=15678})) {
    $t = Test-NetConnection -ComputerName 127.0.0.1 -Port $svc.Port -WarningAction SilentlyContinue
    if ($t.TcpTestSucceeded) {
        Write-Output "$($svc.Name) port $($svc.Port) is listening."
    } else {
        Write-Warning "$($svc.Name) port $($svc.Port) not reachable. Run: docker compose --profile dev up -d"
    }
}
