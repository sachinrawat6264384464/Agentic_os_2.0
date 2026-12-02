<#
.SYNOPSIS
Configures Host Ollama for 8 GB RAM + Docker n8n connectivity and pulls lightweight models.
Run once in PowerShell on Windows host:
  powershell -ExecutionPolicy Bypass -File infra/scripts/setup_ollama_for_n8n.ps1
#>
param(
    [string]$ChatModel = "qwen2.5:3b",
    [string]$EmbedModel = "nomic-embed-text"
)

Write-Output "=== 1. Binding Ollama so Docker n8n (host.docker.internal:11434) can reach it ==="
[Environment]::SetEnvironmentVariable("OLLAMA_HOST", "0.0.0.0:11434", "User")
[Environment]::SetEnvironmentVariable("OLLAMA_MAX_LOADED_MODELS", "1", "User")
[Environment]::SetEnvironmentVariable("OLLAMA_KEEP_ALIVE", "2m", "User")
Write-Output "User env vars set: OLLAMA_HOST=0.0.0.0:11434, OLLAMA_MAX_LOADED_MODELS=1, OLLAMA_KEEP_ALIVE=2m"
Write-Warning "Please restart the Ollama desktop/tray app once so OLLAMA_HOST=0.0.0.0:11434 takes effect."

Write-Output "`n=== 2. Pulling 8 GB RAM friendly Ollama models ==="
ollama pull $ChatModel
ollama pull $EmbedModel

Write-Output "`n=== 3. Installed Ollama Models ==="
ollama list
