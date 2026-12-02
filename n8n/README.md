# n8n Workflows & Host Ollama Integration Guide

## 1. Connecting Docker n8n to Host Ollama (Zero OpenAI Key Required)
1. Run `powershell -ExecutionPolicy Bypass -File infra/scripts/setup_ollama_for_n8n.ps1` and restart the Ollama app so `OLLAMA_HOST=0.0.0.0:11434` is active.
2. Start Docker services: `docker compose --profile dev up -d`.
3. Open **n8n** at `http://localhost:15678` and create your Owner account.
4. In n8n **Credentials → Add Credential → Ollama API**:
   - **Base URL:** `http://host.docker.internal:11434`
   - Test & Save (never use `localhost` inside n8n Docker container).

## 2. Building Your First `n8n + Ollama + FastAPI` Workflow
1. Add **Webhook** node (`n8n-nodes-base.webhook`):
   - HTTP Method: `POST`
   - Path: `mgr/classify`
   - Respond: `Using 'Respond to Webhook' Node`
2. Add **Basic LLM Chain** or **AI Agent** connected to **Ollama Chat Model** (`@n8n/n8n-nodes-langchain.lmChatOllama`, Model: `qwen2.5:3b`) — or an **HTTP Request** node (`POST http://host.docker.internal:11434/api/chat`).
3. Send results back to FastAPI via **HTTP Request** node (`POST http://host.docker.internal:18000/api/v1/events/workflow-result`) with `X-Timestamp` and `X-Signature` (HMAC-SHA256 using `AWF_N8N_WEBHOOK_SECRET`), and reply via **Respond to Webhook** (`n8n-nodes-base.respondToWebhook`).

## 3. Exporting Validated Workflows
After building and testing in n8n UI, export JSON into `n8n/workflows/` (never hand-write unverified workflow JSON):
```powershell
docker exec -u node awf-n8n n8n export:workflow --all --output=/tmp/export.json
```
