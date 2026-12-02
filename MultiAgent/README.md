# SupportFlow AI

SupportFlow AI is a local two-hour assessment implementation for e-commerce support: order lookup/tracking, refund eligibility, idempotent simulated refunds, refund status, escalation tickets, multi-thread conversations, memory compaction, and an MCP stdio tool server.

> **Demo-only identity selection is not production authentication.** Browser workspaces are isolated by a per-browser hash; this UI is unsuitable for a public production deployment without real authentication.

## Architecture

```mermaid
flowchart LR
  UI[Gradio UI] --> G[LangGraph StateGraph]
  G --> N[Validate / Compact / Reason / Validate]
  N --> C[Real MCP stdio client]
  C --> S[FastMCP server]
  S --> DB[(SQLite transactions/checkpoints)]
  G --> DB
  G -. Groq optional .-> LLM[Groq API]
```

`START -> validate session -> memory threshold -> optional compaction -> LLM reasoning -> validate decision -> MCP tool -> verified facts -> reason/response -> validate response -> persist -> END`.

## Quick start

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe scripts\seed_database.py
.\.venv\Scripts\python.exe app.py
```

Open `http://127.0.0.1:7860`.

## Demo flow

1. Select Alice, Bruno, or Camila.
2. Create or switch threads.
3. Try `list my orders`, `track ORD-AL-1001`, or `refund ORD-AL-1001`.
4. Reply `confirm refund ORD-AL-1001` before issuing a refund.
5. Try `escalate this complaint to a human`.
6. Use **Load 35-turn conversation** for the memory demonstration.

## Tests and evaluation

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe evals\run_evaluation.py
```

The evaluation runner is explicitly a deterministic offline mock. It is not real Groq or LLM performance evidence.

## Docker

```powershell
docker build -t supportflow-ai .
docker run --rm -p 7860:7860 --env-file .env supportflow-ai
```

## Hugging Face Spaces

Create a Docker SDK Space, set `GROQ_API_KEY_1` and optionally `GROQ_API_KEY_2` as secrets, push this repository, and use the Dockerfile. A public demo must also add production authentication and an external durable SQLite volume.

## Deployment rollback

Redeploy the previous immutable Git commit/image tag and preserve or restore the SQLite database backup. Never roll back only application code when a transaction schema changed.

## Dataset provenance

No Olist or selected commercial utterance files are claimed to be downloaded or incorporated. `scripts/ingest_olist.py` supports local Olist CSV ingestion if the user supplies the files. The seed script is a deterministic synthetic adaptation, separate from Olist.

Potential sources:
- Olist: https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce
- Olist license/terms: Kaggle dataset page controls redistribution; use only if downloaded under permitted terms.
- Bitext customer support: https://www.kaggle.com/datasets/bitext/Bitext-customer-support-llm-chatbot-training-dataset
- LoCoMo: https://snap.stanford.edu/locomo/
- Multi-Session Chat: https://aclanthology.org/2025.naacl-long.51/

Synthetic fixture data does not imply real e-commerce records.

## Known limits

- The offline planner is deterministic; real Groq integration requires keys and is not exercised unless configured.
- File/image uploads are outside scope.
- SQLite is local and not suitable for horizontally scaled production traffic.
- Browser isolation is not authentication.
- There is no real payment or human notification integration.

## Next steps

Add hosted persistent storage, OIDC authentication, provider-side real-model evaluation, structured LLM JSON tool calls, and distributed MCP worker isolation.
