# Design

## State
`AgentState` contains thread identity, recent messages, rolling summary, verified facts, pending action, turn/compaction counters, execution counters, recent tool calls, usage, cost, and latency.

## Graph
The LangGraph graph validates a trusted server-selected customer/thread, checks memory threshold, optionally compacts, reasons, validates tool decisions, executes only allowlisted MCP tools, updates facts exclusively from verified tool results, handles bounded re-reasoning, validates a response, and persists state/checkpoints.

## Memory
Baseline uses only a recent-message window. Improved compaction retains 12 messages, creates a bounded summary from older text, and keeps verified critical facts. Threshold: 12 retained turns or configured token budget. Summary/tool result text is bounded. Summarization failure is fail-safe and no facts are removed outside the database.

## Security
Customer ID comes from the server-side demo selector, never from the LLM. Tool calls include that ID and MCP revalidates order ownership and thread ownership. Refund eligibility is rechecked inside an SQLite transaction. Duplicate full refunds are prevented by `UNIQUE(order_id)`.

## Database
SQLite stores orders, refunds, support tickets, threads, messages, and checkpoints. All SQL is parameterized.

## Model
Groq is optional. Offline mode uses a deterministic structured planner. Real Groq keys should use primary/fallback key rotation and provider usage metadata; estimated pricing is configurable and never presented as billed cost.

## Latency and cost
Tool latency is measured locally. Provider usage is populated only when returned. Current report contains no provider measurement because keys were not supplied and the evaluation is mocked.
