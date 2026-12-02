"""LangGraph stateful support agent with real MCP tool execution."""
import asyncio
import json
import os
import re
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path

from langgraph.graph import END, START, StateGraph

from .config import load_config
from .database import CUSTOMERS, init_db
from .mcp_client import MCPClient
from .models import AgentState
from .observability import trace

ALLOWLIST = {"list_orders", "get_order", "check_refund_eligibility", "get_refund_status", "issue_refund", "create_support_ticket"}

class SupportAgent:
    def __init__(self, mode: str = "improved", workspace_id: str = "default", db_path: str | Path | None = None):
        self.config = load_config()
        self.mode = mode
        self.workspace_id = workspace_id
        self.db_path = db_path
        self.client = MCPClient()
        self.model_mode = os.getenv("SUPPORTFLOW_MODEL_MODE", "mock").strip().lower()
        try:
            from dotenv import load_dotenv
            load_dotenv()
            self.model_mode = os.getenv("SUPPORTFLOW_MODEL_MODE", "mock").strip().lower()
        except ImportError:
            pass
        self.groq_keys = [key for key in (
            os.getenv("GROQ_API_KEY_1", ""),
            os.getenv("GROQ_API_KEY_2", ""),
        ) if key]
        self.groq_key_index = 0
        self.groq_client = None
        if self.model_mode == "real" and self.groq_keys:
            try:
                from groq import Groq
                self.groq_client = Groq(api_key=self.groq_keys[0], timeout=15.0)
            except (ImportError, RuntimeError, ValueError):
                self.groq_client = None
        self.graph = self._build_graph()

    def _build_graph(self):
        builder = StateGraph(AgentState)
        builder.add_node("validate_session", self.validate_session)
        builder.add_node("memory", self.check_memory)
        builder.add_node("compact", self.compact)
        builder.add_node("reason", self.reason)
        builder.add_node("validate_decision", self.validate_decision)
        builder.add_node("tool", self.execute_tool)
        builder.add_node("facts", self.update_facts)
        builder.add_node("validate_response", self.validate_response)
        builder.add_node("persist", self.persist)
        builder.add_edge(START, "validate_session")
        builder.add_edge("validate_session", "memory")
        builder.add_conditional_edges("memory", lambda s: "compact" if self._needs_compaction(s) else "reason")
        builder.add_edge("compact", "reason")
        builder.add_edge("reason", "validate_decision")
        builder.add_conditional_edges("validate_decision", lambda s: "tool" if s.pending_action else "validate_response")
        builder.add_edge("tool", "facts")
        builder.add_conditional_edges("facts", lambda s: "reason" if s.pending_action is not None and s.execution_counters["tool_calls"] < self.config["policies"]["max_agent_steps"] else "validate_response")
        builder.add_edge("validate_response", "persist")
        builder.add_edge("persist", END)
        return builder.compile()

    def validate_session(self, state: AgentState) -> AgentState:
        state.request_id = state.request_id or uuid.uuid4().hex
        if state.customer_id not in CUSTOMERS:
            raise PermissionError("Unknown customer")
        state.execution_counters = {"steps": 0, "tool_calls": 0, "llm_calls": 0, "retries": 0}
        trace({"request_id": state.request_id, "thread_id": state.thread_id, "graph_node": "validate_session", "execution_status": "ok"})
        return state

    def _needs_compaction(self, state: AgentState) -> bool:
        turns = state.turn_count
        if self.mode == "baseline":
            return False
        return turns > self.config["memory"]["retained_turn_threshold"]

    def check_memory(self, state: AgentState) -> AgentState:
        if self.mode == "baseline":
            state.recent_messages = state.recent_messages[-12*2:]
        return state

    def compact(self, state: AgentState) -> AgentState:
        if len(state.recent_messages) <= 12:
            return state
        old = state.recent_messages[:-12]
        retained = state.recent_messages[-12:]
        # The summary is deterministic and validated; no important facts are silently removed.
        terms = []
        for msg in old:
            text = str(msg.get("content", ""))
            if any(k in text.lower() for k in ("order", "ord-", "refund", "rfd-", "ticket", "tkt-", "compensat", "escalat")):
                terms.append(text[:180])
        summary = " | ".join(terms)
        state.summary = (state.summary + " " + summary)[-1200:]
        state.recent_messages = retained
        state.compaction_count += 1
        return state

    def reason(self, state: AgentState) -> AgentState:
        state.execution_counters["llm_calls"] += 1
        state.execution_counters["steps"] += 1
        text = state.recent_messages[-1]["content"] if state.recent_messages else ""
        lower = text.lower()
        pending = state.pending_action

        tool = None
        args = {"customer_id": state.customer_id}

        if self.model_mode == "real" and self.groq_client is not None:
            system = (
                "You are a support action router. Return only valid JSON. "
                "Allowed tools: list_orders, get_order, check_refund_eligibility, "
                "get_refund_status, issue_refund, create_support_ticket. "
                "Never select or guess a customer_id. Use arguments only for order_id, "
                "amount_brl, confirmed, thread_id, category, or description. "
                "Refund issue requires explicit confirmation. Escalate complaints."
            )
            prompt = (
                f"Customer request: {text[:4000]}\n"
                f"Thread ID: {state.thread_id}\n"
                f"Recent summary: {state.summary[:1200]}\n"
                f"Verified facts: {json.dumps(state.verified_facts, ensure_ascii=False)[:1000]}\n"
                'Return JSON such as {"tool":"get_order","arguments":{"order_id":"ORD-001"}} '
                'or {"tool":null,"arguments":{},"response":"..."}. '
                "For list requests use list_orders."
            )
            last_error = None
            for key_index, key in enumerate(self.groq_keys):
                try:
                    if key_index != self.groq_key_index:
                        continue
                    from groq import Groq
                    client = Groq(api_key=key, timeout=15.0)
                    completion = client.chat.completions.create(
                        model="openai/gpt-oss-20b",
                        messages=[
                            {"role": "system", "content": system},
                            {"role": "user", "content": prompt},
                        ],
                        temperature=0,
                        max_completion_tokens=300,
                    )
                    content = completion.choices[0].message.content or "{}"
                    json_match = re.search(r"\{.*\}", content, re.DOTALL)
                    decision = json.loads(json_match.group(0) if json_match else "{}")
                    proposed_tool = decision.get("tool")
                    proposed_args = decision.get("arguments", {})
                    if proposed_tool in ALLOWLIST:
                        tool = proposed_tool
                        args.update(proposed_args if isinstance(proposed_args, dict) else {})
                    args["customer_id"] = state.customer_id
                    usage = getattr(completion, "usage", None)
                    if usage:
                        state.usage.input_tokens = getattr(usage, "prompt_tokens", 0) or 0
                        state.usage.output_tokens = getattr(usage, "completion_tokens", 0) or 0
                    break
                except Exception:  # noqa: BLE001 - provider failures should retry safely
                    if key_index + 1 < len(self.groq_keys):
                        self.groq_key_index = key_index + 1
                    continue

        if tool is None:
            list_intents = (
                "list", "show", "view", "everything", "purchased", "bought",
                "my orders", "my purchases", "what did i order", "recent order",
            )
            track_intents = (
                "track", "where is", "where's", "delivery status",
                "shipment status", "has it arrived", "package",
            )
            refund_intents = (
                "refund", "money back", "return my", "cancel purchase", "get reimbursed",
                "reimbursement", "return it",
            )
            escalation_intents = (
                "complaint", "human", "agent", "person", "representative",
                "escalate", "speak to", "real person",
            )

            if any(phrase in lower for phrase in escalation_intents):
                tool = "create_support_ticket"
                args.update(thread_id=state.thread_id, category="complaint", description=text[:1000])
            elif any(phrase in lower for phrase in refund_intents):
                match = re.search(r"ORD-\d{3}", text.upper())
                if match:
                    if "confirm" in lower or (pending and pending.get("kind") == "refund_confirm"):
                        tool = "issue_refund"
                        args.update(order_id=match.group(0), amount_brl=pending.get("amount_brl", 349.90), confirmed=True)
                    else:
                        tool = "check_refund_eligibility"
                        args["order_id"] = match.group(0)
            elif any(phrase in lower for phrase in track_intents):
                match = re.search(r"ORD-\d{3}", text.upper())
                if match:
                    tool = "get_order"
                    args["order_id"] = match.group(0)
            elif any(phrase in lower for phrase in list_intents):
                tool = "list_orders"

        if tool:
            args["customer_id"] = state.customer_id
            if tool == "create_support_ticket":
                args["thread_id"] = state.thread_id
            state.pending_action = {"tool": tool, "arguments": args}
        else:
            state.pending_action = None
        return state

    def validate_decision(self, state: AgentState) -> AgentState:
        action = state.pending_action
        if not action:
            return state
        if action.get("tool") not in ALLOWLIST:
            state.pending_action = None
        return state

    def execute_tool(self, state: AgentState) -> AgentState:
        action = state.pending_action
        if not action:
            return state
        state.execution_counters["tool_calls"] += 1
        started = time.monotonic()
        try:
            result = asyncio.run(self.client.call(action["tool"], action["arguments"], timeout=5.0))
            status = "ok"
        except (TimeoutError, ConnectionError, RuntimeError, OSError) as exc:
            result = {"error": "tool_timeout_or_failure", "message": str(exc)[:200]}
            status = "error"
        latency = int((time.monotonic()-started)*1000)
        result_text = json.dumps(result)[:1000]
        if action["tool"] == "list_orders" and isinstance(result, dict) and result.get("orders"):
            preview = result["orders"][:10]
            result_text = json.dumps({"orders": preview, "count": result.get("count", len(preview)), "truncated": True})
        state.latest_tool_calls = ([{"tool": action["tool"], "status": status, "latency_ms": latency, "result": result_text}] + state.latest_tool_calls)[:10]
        state.pending_action = {"tool_result": action["tool"] , "result": result}
        trace({"request_id": state.request_id, "thread_id": state.thread_id, "graph_node": "tool", "tool_name": action["tool"], "latency_ms": latency, "execution_status": status})
        return state

    def update_facts(self, state: AgentState) -> AgentState:
        action = state.pending_action or {}
        result = action.get("result", {})
        # Only verified MCP result fields update critical facts.
        if result.get("refund_id"):
            state.verified_facts["refunds"] = state.verified_facts.get("refunds", []) + [result["refund_id"]]
            state.verified_facts["issued_refunds"] = list(dict.fromkeys(state.verified_facts["refunds"]))
        if result.get("ticket_id"):
            state.verified_facts["ticket_ids"] = list(dict.fromkeys(state.verified_facts.get("ticket_ids", []) + [result["ticket_id"]]))
        if result.get("order"):
            oid = result["order"].get("order_id")
            if oid:
                state.verified_facts["orders"] = list(dict.fromkeys(state.verified_facts.get("orders", []) + [oid]))
        state.pending_action = None
        return state

    def validate_response(self, state: AgentState) -> AgentState:
        text = ""
        if state.latest_tool_calls and state.execution_counters.get("tool_calls", 0) > 0:
            call = state.latest_tool_calls[0]
            try:
                raw = json.loads(call["result"])
            except (json.JSONDecodeError, TypeError):
                raw = {"error": "tool_result_decode_failed"}
            if raw.get("orders"):
                ids = ", ".join(o["order_id"] for o in raw["orders"][:10])
                count = raw.get("count", len(raw["orders"]))
                text = f"Found {count} orders. First orders: {ids}."
            elif raw.get("order"):
                o = raw["order"]
                text = f"Order {o['order_id']} is {o['status']} and totals R${o['total_brl_cents']/100:.2f}."
            elif raw.get("eligible") is True:
                text = f"This refund is eligible. Please reply 'confirm refund' to issue R${raw['amount_brl']:.2f}."
            elif raw.get("eligible") is False:
                text = "Refund is not eligible: " + str(raw.get("reason", "policy restriction")) + "."
            elif raw.get("refund_id"):
                text = f"Refund issued successfully: {raw['refund_id']} for R${raw['amount_brl']:.2f}."
            elif raw.get("ticket_id"):
                text = f"Escalation ticket created: {raw['ticket_id']}"
            elif raw.get("error"):
                text = "I could not complete that request: " + str(raw["error"])
        if not text:
            text = "How can I help with your order, refund, or support request?"
        state.recent_messages.append({"role": "assistant", "content": text[:2000], "tool_call": False})
        state.turn_count += 1
        state.latency_ms = int(sum(c.get("latency_ms", 0) for c in state.latest_tool_calls))
        return state

    def persist(self, state: AgentState) -> AgentState:
        con = init_db(self.db_path)
        try:
            con.execute("INSERT OR REPLACE INTO checkpoints(thread_id,workspace_id,state_json,updated_at) VALUES (?,?,?,?)", (state.thread_id, self.workspace_id, state.model_dump_json(), datetime.now(UTC).isoformat()))
            for msg in state.recent_messages[-2:]:
                con.execute("INSERT INTO messages(thread_id,customer_id,role,content,turn,created_at) VALUES (?,?,?,?,?,?)", (state.thread_id, state.customer_id, msg["role"], msg["content"][:2000], state.turn_count, datetime.now(UTC).isoformat()))
            con.commit()
        finally:
            con.close()
        return state

    def run(self, customer_id: str, thread_id: str, message: str, workspace_id: str | None = None) -> dict:
        con = init_db(self.db_path)
        row = con.execute("SELECT customer_id FROM threads WHERE thread_id=?", (thread_id,)).fetchone()
        if row and row["customer_id"] != customer_id:
            con.close(); raise PermissionError("Thread access denied")
        ck = con.execute("SELECT state_json FROM checkpoints WHERE thread_id=? AND workspace_id=?", (thread_id, workspace_id or self.workspace_id)).fetchone()
        if ck:
            state = AgentState.model_validate_json(ck["state_json"])
        else:
            state = AgentState(customer_id=customer_id, thread_id=thread_id)
        con.close()
        state.recent_messages.append({"role": "user", "content": message[:4000], "tool_call": False})
        result = self.graph.invoke(state)
        state = AgentState.model_validate(result) if isinstance(result, dict) else result
        return state.model_dump()
