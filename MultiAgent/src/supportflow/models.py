from pydantic import BaseModel, Field


class ToolDecision(BaseModel):
    tool: str | None = None
    arguments: dict = Field(default_factory=dict)
    response: str | None = None
    confirmed: bool = False

class LLMUsage(BaseModel):
    input_tokens: int = 0
    output_tokens: int = 0

class AgentState(BaseModel):
    request_id: str = ""
    customer_id: str
    thread_id: str
    recent_messages: list[dict] = Field(default_factory=list)
    summary: str = ""
    verified_facts: dict = Field(default_factory=dict)
    pending_action: dict | None = None
    turn_count: int = 0
    compaction_count: int = 0
    execution_counters: dict = Field(default_factory=lambda: {"steps": 0, "tool_calls": 0, "llm_calls": 0, "retries": 0})
    latest_tool_calls: list[dict] = Field(default_factory=list)
    usage: LLMUsage = Field(default_factory=LLMUsage)
    estimated_cost_usd: float = 0.0
    latency_ms: int = 0
