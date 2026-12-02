# SupportFlow AI — Developer Architecture Overview

## 1. System Purpose

SupportFlow AI is a local demonstration support application for e-commerce conversations. It combines a Gradio interface, a LangGraph state machine, a FastMCP stdio tool server, SQLite persistence and an optional Groq model provider.

The implementation supports:

- Order listing and tracking
- Refund eligibility checks
- Explicit-confirmation refund issuance
- Refund idempotency
- Human-escalation tickets
- Independent conversation threads
- Memory compaction
- Agent execution inspection
- Deterministic offline evaluation

## 2. Component Map

```mermaid
flowchart TB
  UI[app.py<br/>Gradio UI] --> AG[SupportAgent<br/>src/supportflow/agent.py]
  AG --> LG[LangGraph StateGraph]
  LG --> PLAN[Reasoning / Planning]
  PLAN --> DEC[Decision Validation]
  DEC --> MCP[MCPClient<br/>src/supportflow/mcp_client.py]
  MCP -->|stdio| SV[FastMCP Server<br/>mcp_server/server.py]
  SV --> DB[(SQLite<br/>supportflow.db)]
  AG --> MODEL[Groq optional]
  AG --> STATE[Pydantic State<br/>src/supportflow/models.py]
  LG --> CP[Checkpoints / Messages]
  CP --> DB
```

| Area | Key files | Responsibility |
|---|---|---|
| Presentation | `app.py` | Gradio controls, workspace/thread behavior, chat UI and state inspector |
| Agent orchestration | `src/supportflow/agent.py` | LangGraph nodes, routing, memory, tool calls and persistence |
| State contracts | `src/supportflow/models.py` | Pydantic agent state and usage structures |
| MCP transport | `src/supportflow/mcp_client.py` | Launches the MCP server over stdio and decodes results |
| Tool implementation | `mcp_server/server.py` | Ownership, policy, transactional mutations and ticket creation |
| Database | `src/supportflow/database.py` | SQLite connections and schema initialization |
| Configuration | `config.yaml` | Memory, policy, model, timeout and pricing settings |
| Tracing | `src/supportflow/observability.py` | Structured JSON events and basic PII masking |
| Seed and fixtures | `scripts/`, `evals/` | Demo data generation and deterministic evaluation |

## 3. Request Lifecycle

```mermaid
sequenceDiagram
  participant Browser
  participant Gradio as app.py
  participant Agent as SupportAgent
  participant Graph as LangGraph
  participant MCP as MCP stdio client/server
  participant DB as SQLite

  Browser->>Gradio: Message + selected customer + thread
  Gradio->>Agent: run(customer_id, thread_id, message)
  Agent->>DB: Verify thread ownership
  Agent->>DB: Load checkpoint
  Agent->>Graph: Invoke AgentState
  Graph->>Graph: validate_session
  Graph->>Graph: check_memory / compact
  Graph->>Graph: reason
  Graph->>Graph: validate_decision
  Graph->>MCP: Call allowlisted tool
  MCP->>DB: Transactional lookup or mutation
  DB-->>MCP: Verified result
  MCP-->>Graph: Structured result
  Graph->>Graph: Update verified facts
  Graph->>Graph: Validate and form response
  Graph->>DB: Persist checkpoint and messages
  Agent-->>Gradio: Serialized result
  Gradio-->>Browser: Chat history + inspector state
```

### Runtime stages

1. **UI entry:** `app.py.send()` verifies thread ownership and calls `SupportAgent.run()`.
2. **Checkpoint recovery:** the agent loads state for the thread and workspace.
3. **Session validation:** identity existence and execution counters are initialized.
4. **Memory stage:** baseline mode trims recent messages; improved mode may compact.
5. **Reasoning:** the Groq or deterministic planner proposes a tool.
6. **Decision validation:** the proposed tool must exist in the allowlist.
7. **MCP execution:** the tool call is executed through stdio with a 5-second timeout.
8. **Fact update:** critical facts change only from MCP results.
9. **Response validation:** the final text is derived from verified tool output.
10. **Persistence:** checkpoint JSON and the newest messages are stored in SQLite.

## 4. LangGraph State Machine

`AgentState` is defined in `src/supportflow/models.py` and includes:

- `request_id`, `customer_id`, `thread_id`
- `recent_messages`, `summary`, `verified_facts`
- `pending_action`, `turn_count`, `compaction_count`
- Execution counters for steps, tool calls, LLM calls and retries
- Latest tool-call history
- Provider usage and estimated-cost fields
- End-to-end tool latency

### Graph nodes

```text
START
  -> validate_session
  -> memory
  -> [compact if threshold exceeded, otherwise reason]
  -> reason
  -> validate_decision
  -> [tool if pending_action exists, otherwise validate_response]
  -> execute tool
  -> update facts
  -> [reason for bounded retry, otherwise validate_response]
  -> validate_response
  -> persist
  -> END
```

The graph limits agent execution to `max_agent_steps: 8`. Tool latency is recorded per call and aggregated into state latency.

## 5. Planning and Tools

### Tool allowlist

The agent can request only:

- `list_orders`
- `get_order`
- `check_refund_eligibility`
- `get_refund_status`
- `issue_refund`
- `create_support_ticket`

The MCP client (`src/supportflow/mcp_client.py`) starts the server in a Python stdio process for each tool call and parses structured or text MCP responses.

### Deterministic planner

The default offline planner uses intent phrases and order-ID regexes. It does not use the model provider and is intended for demo/runtime predictability.

- List language routes to `list_orders`
- Tracking language plus `ORD-*` routes to `get_order`
- Refund language routes first to `check_refund_eligibility`
- Text containing `confirm` routes to `issue_refund`
- Complaint/escalation language routes to `create_support_ticket`

### Real Groq mode

`SUPPORTFLOW_MODEL_MODE=real` enables Groq when a key is configured. The implementation sends:

- A support-action-router system prompt
- The latest 4,000 characters of request text
- Thread ID
- A 1,200-character summary
- A 1,000-character verified-facts view
- A JSON response example

The prompt prohibits selecting `customer_id`, restricts arguments and requires explicit refund confirmation. The model is configured for `openai/gpt-oss-20b` at temperature zero. Provider usage metadata is captured only when returned.

## 6. MCP Security and Business Policy

The MCP server is the authoritative policy boundary.

For every order operation it verifies that:

- The order exists
- The order belongs to the supplied customer

For `issue_refund`, a SQLite transaction additionally verifies:

- Explicit `confirmed=true`
- No existing refund for the order
- Delivered status
- Purchase within 30 days
- Amount is at most R$500
- Amount does not exceed the order total

The refund table has `UNIQUE(order_id)`, and ticket creation verifies that the thread belongs to the customer. The UI or LLM must not be treated as authoritative for identity or policy decisions.

## 7. Database Architecture

SQLite is initialized in `src/supportflow/database.py`.

| Table | Purpose |
|---|---|
| `orders` | Order identity, ownership, status, dates and amount |
| `refunds` | Issued refunds and order-level idempotency |
| `tickets` | Human-escalation records |
| `threads` | Thread/customer/workspace ownership |
| `messages` | Chat transcript rows |
| `checkpoints` | Serialized agent state by thread/workspace |
| `order_identity_map` | Source/seed order ID mapping |

SQLite is configured with foreign keys and WAL mode. Application SQL is parameterized. MCP mutation operations begin transactions and roll back on policy or database errors.

## 8. Memory Compaction

Baseline mode keeps the newest 24 message entries.

Improved mode:

- Triggers after `turn_count > 12`
- Retains the newest 12 messages
- Extracts policy-relevant text from older messages
- Keeps text containing order, refund, ticket, compensation or escalation terms
- Caps the summary at 1,200 characters
- Preserves verified order, refund and ticket IDs separately

The summary is deterministic extraction rather than a model-generated summary. Critical facts are never invented by the compactor; fact IDs come only from verified tool responses.

## 9. Data Flow and Seeding

`scripts/seed_database.py` reads `data/olist_orders.csv`, which contains 500 source rows, and creates:

- `ORD-001` through `ORD-500`
- `CUS-001` through `CUS-100`
- Five generated orders per customer
- Deterministic synthetic amounts
- Source-to-demo ID audit mappings

It is a synthetic demo adaptation. It does not claim that real Olist identities or payment records are represented.

`mapping_audit.json` records source totals and customer/order mapping format.

## 10. Conversation and Workspace Ownership

A workspace ID is a short SHA-256-derived hash of browser request metadata. It separates threads visually and at the checkpoint level, but it is not authentication.

Thread ownership is checked in both `app.py` and MCP ticket handling. MCP order tools recheck customer ownership independently. The LLM can never select a customer from free text; `customer_id` is replaced by server/UI-selected state before tool execution.

## 11. Testing and Evaluation Architecture

### Unit and integration tests

- `tests/test_agent.py`: memory compaction and verified facts
- `tests/test_database.py`: schema and refund uniqueness
- `tests/test_mcp.py`: real stdio round trip and cross-customer denial
- `tests/test_security.py`: thread ownership and customer isolation
- `tests/test_evaluation.py`: offline evaluation thresholds
- `tests/test_olist_mapping.py`: source row and customer range validation

### Automated checks

- Pytest: `python -m pytest -q`
- Ruff: `python -m ruff check .`
- Database seed: `python scripts/seed_database.py`
- Offline evaluation: `python evals/run_evaluation.py`

The evaluation runner contains 18 fixture cases covering successful actions, duplicate refunds, expiration, amount limits, unauthorized access, prompt injection, malformed inputs and bounded execution. It is explicitly a deterministic mock and is not real-model evidence.

The latest report records:

- 17/18 fixture cases passed
- 94.44% baseline task success
- 94.44% improved task success
- 100% fixture security pass

## 12. Custom Scripts

| Script | Role |
|---|---|
| `scripts/seed_database.py` | Reset demo data and seed 500 mapped orders |
| `scripts/run_demo.py` | Wrapper/import entry for seed behavior |
| `scripts/ingest_olist.py` | Optional ingestion of locally supplied Olist CSV files |
| `evals/run_evaluation.py` | Baseline/improved deterministic mock evaluation |

## 13. Observability

The system emits JSON log events for session validation and MCP tool execution. Events contain request/thread IDs, graph node, tool name, status and latency. The observability module masks email-like strings and numeric sequences of at least 11 digits.

Provider token usage is populated only from provider metadata. The `estimated_cost_usd` field is not currently calculated by the runtime, so it must not be presented as billed cost.

## 14. Deployment Shape

The Docker image installs dependencies, copies the project, seeds SQLite and starts Gradio on port 7860. Fly configuration enables real model mode, HTTPS, auto-stop and a single 1 GB machine.

SQLite is local to the machine/container. Production use requires managed persistent storage or an external database.

## 15. Known Architectural Constraints

- No production authentication or authorization provider
- Single-machine SQLite persistence
- No real payment/refund provider
- No actual human-ticket notification system
- MCP server spawned per tool call
- Keyword/regex fallback instead of model-backed planning
- Deterministic compaction instead of semantic summarization
- Mock evaluation rather than real Groq benchmark
- Estimated cost field is not calculated
- Checkpoints are serialized Pydantic JSON without migration/versioning
- Legacy fixture IDs differ from current seeded order/customer formats

## 16. Recommended Next Iterations

### Security and identity

- Add OIDC/SAML authentication
- Derive customer identity from verified identity claims
- Add authorization middleware and UI CSRF/rate controls
- Use secret managers and key rotation
- Add strict audit retention and PII redaction

### Transactions and integrations

- Integrate a real payment provider
- Add provider idempotency keys and refund audit records
- Centralize policy in a shared, tested engine
- Use integer cents end to end
- Integrate ticketing/human-agent notifications

### MCP and orchestration

- Replace decoded JSON text with typed MCP result models
- Use persistent MCP worker isolation or hosted MCP infrastructure
- Add retry/backoff, deadlines and circuit breakers
- Add per-node metrics and distributed tracing
- Add replay-safe database transactions

### Memory and model quality

- Add token-count-based compaction
- Version summaries and merge verified facts rather than concatenating text
- Use structured model output/schema validation
- Implement real provider fallback and model-key rotation
- Add model-backed summarization with deterministic validation
- Run adversarial grounding, tool-call and refusal evaluation

### Data and operations

- Replace local SQLite with managed PostgreSQL for production
- Add migrations, backups and checkpoint schema versions
- Add metrics for tool failure, P95 latency, compaction, authorization denial and task success
- Add database concurrency and simultaneous-refund tests
- Add real-browser smoke tests and alignment between fixtures and seed IDs
