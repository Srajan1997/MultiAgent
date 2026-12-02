# SupportFlow AI — End-to-End Implementation Documentation

## 1. Purpose and Current Scope

SupportFlow AI is a demo e-commerce support application that provides:

- Order listing and tracking
- Refund eligibility checks
- Confirmed, idempotent simulated refunds
- Refund status lookup
- Support-ticket escalation
- Multiple customer threads within a browser workspace
- Short-term memory compaction
- Deterministic mock planning and optional Groq model planning
- MCP stdio tool execution backed by SQLite

This is a demonstration system, not a production customer-support or payment platform. The customer selector is server/UI state and must not be interpreted as production authentication.

## 2. High-Level Architecture

```mermaid
flowchart LR
  U[Browser / Gradio UI] -->|customer, thread, message| G[LangGraph Agent]
  G --> V[Session validation]
  V --> M[Memory check]
  M --> C[Optional compaction]
  C --> R[Reason / deterministic or Groq planner]
  R --> D[Decision validation]
  D -->|allowlisted tool| X[MCPClient stdio transport]
  X --> S[FastMCP server]
  S --> T[Atomic SQLite transaction]
  T --> S
  S --> X
  X --> G
  G --> F[Verified-fact update]
  F --> O[Response validation]
  O --> P[Persistence]
  P --> DB[(SQLite)]
```

The primary runtime components are:

| Component | File | Responsibility |
|---|---|---|
| Gradio UI | `app.py` | Workspace isolation, customer/thread selection, chat, fixture loading, reset, inspector display |
| LangGraph agent | `src/supportflow/agent.py` | Graph nodes, state, planning, MCP execution, compaction, response and persistence logic |
| Agent state | `src/supportflow/models.py` | Pydantic state, usage, counters, tool history and verified facts |
| MCP client | `src/supportflow/mcp_client.py` | Spawns MCP server over stdio and calls tools with a timeout |
| MCP server | `mcp_server/server.py` | Authoritative ownership and refund-policy enforcement |
| SQLite access | `src/supportflow/database.py` | Schema, connection setup, WAL mode and parameterized access |
| Configuration | `config.yaml` | Memory, policy, model, timeout and pricing settings |
| Observability | `src/supportflow/observability.py` | Structured JSON logs and lightweight PII masking |
| Data seeding | `scripts/seed_database.py` | Deterministic mapping of uploaded CSV orders into demo records |

## 3. User and Request Workflow

1. The UI derives a browser/workspace identifier from client host and user agent.
2. The UI validates or creates a thread for the selected customer and workspace.
3. The user submits a message.
4. The UI loads the most recent checkpoint for the thread/workspace.
5. The graph appends the user message to recent state.
6. Session validation verifies the customer exists and initializes execution counters.
7. Memory handling trims state or compacts older messages according to the selected mode.
8. The reason node selects an allowlisted action using:
   - Groq when `SUPPORTFLOW_MODEL_MODE=real` and keys are available; otherwise
   - the deterministic offline keyword/regex planner.
9. Decision validation permits only the six MCP tools.
10. MCP execution creates a fresh stdio server session and calls the tool.
11. The facts node updates critical facts only from verified MCP response fields.
12. The response node converts the verified tool result into a user-facing response.
13. The persist node writes the checkpoint and recent messages to SQLite.

## 4. Agent Tools

All MCP tools are allowlisted in `ALLOWLIST` in `src/supportflow/agent.py`.

| Tool | Purpose | Key arguments | Server validation |
|---|---|---|---|
| `list_orders` | List an authenticated customer’s orders | `customer_id` | No cross-customer result leakage |
| `get_order` | Retrieve one order | `customer_id`, `order_id` | Order must exist and belong to customer |
| `check_refund_eligibility` | Check refund eligibility | `customer_id`, `order_id` | Ownership plus delivered status, 30-day window and R$500 limit |
| `get_refund_status` | Return refund status or `none` | `customer_id`, `order_id` | Ownership validation |
| `issue_refund` | Issue a simulated full refund | `customer_id`, `order_id`, `amount_brl`, `confirmed` | Explicit confirmation, ownership, policy recheck and uniqueness |
| `create_support_ticket` | Create an escalation ticket | `customer_id`, `thread_id`, `category`, `description` | Thread ownership and Pydantic input constraints |

Tool calls use MCP stdio rather than direct database calls. The MCP server starts a fresh SQLite transaction for each tool and closes connections safely. The configured tool timeout is 5 seconds and the graph limit is 8 agent steps.

## 5. Prompt and Model Routing

### Real model mode

Set `SUPPORTFLOW_MODEL_MODE=real` and provide one or both Groq key variables:

- `GROQ_API_KEY_1`
- `GROQ_API_KEY_2`

The real-model system instruction tells the model to:

- Return only JSON
- Use only allowlisted tools
- Never select or guess `customer_id`
- Use arguments only for order, refund, thread, category or description fields
- Require explicit refund confirmation
- Escalate complaint language

The user prompt includes:

- The latest customer request, limited to 4,000 characters
- Thread ID
- The rolling summary, limited to 1,200 characters
- Verified facts, limited to 1,000 characters
- An example JSON decision
- A list-order hint

The configured provider model is `openai/gpt-oss-20b`, temperature `0`, with a 300-token completion limit. The configuration also declares `llama-3.1-8b-instant` as a fallback model, but the current implementation’s active retry logic rotates available Groq API keys rather than switching provider models. Provider usage is retained only when Groq returns usage metadata.

### Deterministic mock mode

When real mode is unavailable or no key is configured, a deterministic planner recognizes:

- List intent: list, show, view, purchased, bought and similar phrases
- Tracking intent: track, where is, delivery or shipment status
- Refund intent: refund, money back, cancel purchase and reimbursement phrases
- Escalation intent: complaint, human, agent, person, representative or escalate

A refund is initially routed to eligibility. Explicit text containing `confirm`, or pending refund confirmation state, routes to `issue_refund`.

## 6. LangGraph State and Node Flow

`AgentState` in `src/supportflow/models.py` contains:

- Request and thread identity
- Customer ID
- Recent messages
- Rolling summary
- Verified facts
- Pending action/tool result
- Turn and compaction counters
- Step/tool/LLM/retry counters
- Latest tool calls
- Provider token usage
- Estimated cost field
- Aggregated tool latency

Graph edges are:

```text
START
  -> validate_session
  -> memory
  -> [compact if improved mode and threshold exceeded, otherwise reason]
  -> reason
  -> validate_decision
  -> [tool if pending, otherwise validate_response]
  -> execute tool
  -> update verified facts
  -> [reason for bounded retry if pending and step limit not reached, otherwise validate_response]
  -> validate_response
  -> persist
  -> END
```

## 7. Memory Compaction

The application has baseline and improved memory behavior:

- **Baseline:** retains only the newest 24 recent message entries.
- **Improved:** compacts when `turn_count` exceeds the configured threshold of 12.
- **Retained window:** the newest 12 messages remain intact.
- **Older text:** is summarized deterministically; no model call is used for summarization.
- **Summary filter:** retains text containing order, refund, ticket, compensation or escalation keywords.
- **Summary bound:** maximum 1,200 characters.
- **Tool-result bound:** recorded tool result is limited to 1,000 characters.
- **List-result bound:** list responses are truncated to at most 10 preview orders.
- **Critical fact retention:** verified order IDs, refund IDs and ticket IDs remain in `verified_facts`.

The 35-turn fixture is loaded by repeatedly calling the agent. The fixture creates 35 turns, with an order-style request near the end, to demonstrate that compacted state can still carry verified facts and recent context.

Important caveat: compaction is deterministic extraction rather than LLM summarization. It cannot infer new facts and deliberately limits old text to policy-relevant terms.

## 8. SQLite Database Tables

The schema is created in `src/supportflow/database.py`.

| Table | Primary/unique key | Purpose |
|---|---|---|
| `orders` | `order_id` | Demo order ownership, status, purchase/delivery dates and amount |
| `refunds` | `refund_id`; unique `order_id` | Issued simulated refunds and idempotency |
| `tickets` | `ticket_id` | Human escalation records |
| `threads` | `thread_id` | Customer/workspace chat ownership |
| `messages` | autoincrement `id` | Stored user and assistant messages |
| `checkpoints` | `thread_id` | Serialized LangGraph state per thread/workspace |
| `order_identity_map` | `order_id` | Created by the seed script to connect demo IDs to source CSV IDs |

SQLite settings include:

- Foreign keys enabled
- WAL journal mode
- 5-second connection timeout
- Parameterized SQL in application and MCP code
- `UNIQUE(order_id)` in refunds to prevent duplicate full refunds

### Refund transaction policy

The MCP `issue_refund` transaction revalidates:

1. The order exists.
2. The order belongs to the supplied customer.
3. `confirmed` is true.
4. No existing refund has the order ID.
5. The order status is `delivered`.
6. Purchase is within 30 calendar days.
7. Amount is positive, no greater than R$500 and no greater than the order total.

The server returns explicit policy errors for unauthorized access, missing orders, missing confirmation, duplicate refunds, non-delivery, expiration and amount limits.

## 9. Customer and Workspace Isolation

The UI currently offers 100 generated customer IDs and server-side thread ownership. User text is never used to select the current identity.

Workspace IDs are a SHA-256 prefix derived from browser/request metadata:

```text
SHA256(client host + user agent)[0:16]
```

Thread lookup and mutation verify the thread belongs to the selected customer. The MCP server independently verifies order ownership and ticket thread ownership. Browser/workspace isolation is not authentication and should not be relied upon for production traffic.

## 10. Data and Seeding

`data/olist_orders.csv` contains 500 source order rows. The seed script:

1. Reads the CSV.
2. Deletes prior mutable application data.
3. Assigns each sequential 5-row group to `CUS-001` through `CUS-100`.
4. Maps source order IDs to `ORD-001` through `ORD-500`.
5. Generates deterministic demo amounts in R$50–R$500.
6. Creates `order_identity_map` audit records.
7. Writes `data/mapping_audit.json`.

This is a synthetic adaptation of the uploaded source data. It is not a claim that real Olist identities or payments are represented.

## 11. Custom Scripts

| Script | Command | Function |
|---|---|---|
| Seed database | `python scripts/seed_database.py` | Clears demo mutable data and imports 500 synthetic order records |
| Demo wrapper | `python scripts/run_demo.py` | Imports seed script behavior for convenience |
| Olist ingestion | `python scripts/ingest_olist.py` | Optional normalization of local Olist CSV files when present |
| Evaluation runner | `python evals/run_evaluation.py` | Runs 18 deterministic mock cases for baseline and improved modes |

`ingest_olist.py` does not claim external data download. It only processes local files in `datasets/olist/` when present.

## 12. Automated Tests

### Test suite

Run:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Current test files cover:

| File | Coverage |
|---|---|
| `test_agent.py` | Compaction and critical-fact behavior |
| `test_database.py` | Schema and refund `UNIQUE(order_id)` enforcement |
| `test_mcp.py` | Real MCP stdio round trip and cross-customer denial |
| `test_security.py` | Thread ownership and prompt-injection/customer-isolation guard |
| `test_evaluation.py` | Offline evaluation thresholds |
| `test_olist_mapping.py` | 500 source rows and 100 source-customer ID range |

The suite has also been reported as 8 tests passing.

### Lint

```powershell
.\.venv\Scripts\python.exe -m ruff check .
```

### Seed

```powershell
.\.venv\Scripts\python.exe scripts\seed_database.py
```

### Offline evaluation

```powershell
.\.venv\Scripts\python.exe evals\run_evaluation.py
```

The runner is explicitly labeled `deterministic_mock_not_real_llm`. It uses 18 fixture cases and does not make Groq or other model calls.

The checked report shows:

- 17/18 cases passed
- Baseline task success: 94.44%
- Improved task success: 94.44%
- Security pass rate: 100%
- No provider tokens measured
- No real-model latency measured

These figures are evidence for fixture logic, not evidence of real LLM accuracy.

## 13. Evaluation Fixtures

`evals/fixtures/fixed_cases.json` covers:

- Order listing and tracking
- Invalid orders
- Eligibility and confirmed refunds
- Duplicate refunds
- Expired refunds and amount limits
- Human escalation
- Unauthorized order access
- Prompt injection
- Thread resume and customer isolation
- Compaction recall
- Invalid tool arguments
- Timeout behavior
- Maximum-step exhaustion

Several fixture strings use legacy `ORD-AL-*`, `ORD-BR-*` and `cust-alice` identifiers. The current seed uses `ORD-001` through `ORD-500` and `CUS-*`, so the fixture is primarily a deterministic mock contract and should not be mistaken for end-to-end data generated by the seed script.

## 14. Observability and Cost

The observability module emits structured JSON log events for session, tool and execution status. Tool latency is measured with a monotonic clock.

Provider usage fields are populated only from real provider usage metadata. The application has no implementation that calculates `estimated_cost_usd`; it remains `0.0` unless populated externally. Displayed equivalent paid cost is therefore not a measured billed cost.

Logs mask email-like strings and numeric sequences of at least 11 digits, but sensitive fields can still require stronger redaction, retention limits and audit controls before production use.

## 15. Deployment

The Docker image:

- Uses Python 3.11 slim
- Installs requirements
- Copies the application
- Runs the seed script at image build time
- Starts Gradio on port 7860

Fly.io configuration sets real model mode but secrets must be supplied separately. SQLite storage is local and ephemeral unless a durable volume or external database is configured.

## 16. Known Limitations

- Demo identities are not authentication.
- Browser workspace isolation is not suitable for hostile/public production traffic.
- SQLite is local and does not support horizontal scaling or strong multi-machine durability.
- The database is re-seeded from image build state and needs managed backups/volumes.
- There is no real payment integration.
- Ticket creation does not notify a human or integrate a ticketing platform.
- File/image uploads are unsupported.
- There is no complete real-provider evaluation with adversarial and user-derived test sets.
- The mock evaluation is not an LLM quality benchmark.
- The cost field is not calculated from provider usage.
- Thread state persistence is a full JSON checkpoint without formal schema migration/versioning.
- The fixture is partly inconsistent with current seeded ID formats.
- Deterministic summarization may lose relevant context outside keyword matches.

## 17. Recommended Improvements

### Security and identity

1. Replace demo identity selection with OIDC or equivalent authentication.
2. Bind customer IDs exclusively to authenticated identity claims.
3. Use server-side authorization middleware for every UI and MCP call.
4. Store secret/provider keys outside source control and images.
5. Add CSRF, rate limiting, audit logging and content-length limits at the UI boundary.

### Refund correctness

1. Integrate an actual payment/refund provider.
2. Store idempotency keys and provider refund IDs.
3. Record a complete refund audit trail with actor, reason and timestamps.
4. Move eligibility and mutation to a tested policy engine shared by UI, MCP and evaluation code.
5. Add decimal/cents-only arithmetic throughout and remove floating-point refund amounts.

### MCP and graph

1. Add typed Pydantic models for every MCP response.
2. Define structured MCP tool schemas and tool results instead of string-decoded JSON.
3. Add circuit breakers, retries with backoff and explicit tool-result correlation IDs.
4. Add request deadlines and per-node latency budgets.
5. Use a persistent MCP worker/session pool or hosted MCP service rather than spawning per call.

### Memory and model quality

1. Replace keyword extraction with bounded LLM summarization plus deterministic safety validation.
2. Store summaries as versioned entities and merge facts instead of appending text.
3. Add token-count-based compaction rather than turn-count-only logic.
4. Separate conversation memory from verified facts and policy state.
5. Use structured model output with JSON schema enforcement.
6. Implement provider-model fallback and key rotation correctly, not only key retry.
7. Add real-model offline evaluation for grounding, refusal behavior and tool-call correctness.

### Persistence and operations

1. Replace SQLite with managed PostgreSQL for concurrent production traffic.
2. Add database migrations and checkpoint schema versioning.
3. Add automated backups and disaster recovery procedures.
4. Add retry-safe message persistence and database transaction boundaries around the whole request.
5. Add metrics for task success, security denial rate, tool failure, compaction frequency and P95 latency.

### Testing

1. Run the MCP server and actual agent graph against a seeded temporary database in every test.
2. Align fixture IDs with the real seed dataset.
3. Split unit, integration, security and live-model evaluation suites.
4. Add concurrency tests for simultaneous refund requests.
5. Add prompt-injection, cross-thread, replay and malformed-tool-result adversarial cases.
6. Make evaluation fail on model/tool-call drift and publish provider/model versions.
7. Add a browser smoke test for identity switching, thread creation and reset behavior.

### Customer experience

1. Present refunds as a two-step explicit confirmation with a stable action ID.
2. Show policy rejection reasons clearly and consistently.
3. Support ticket status and human-agent handoff.
4. Add UI controls for thread archive/delete and message export.
5. Add order and refund status timelines.

## 18. Startup and Demo Runbook

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe scripts\seed_database.py
.\.venv\Scripts\python.exe app.py
```

Open `http://127.0.0.1:7860`.

Then:

1. Select a demo customer.
2. Create or switch a thread.
3. Send `list my orders`.
4. Send `track ORD-0001`.
5. Send `refund ORD-0001` and verify eligibility.
6. Send `confirm refund ORD-0001`.
7. Send `escalate this complaint to a human`.
8. Load the 35-turn fixture and inspect the summary, facts and tool history.
