import hashlib
import os
import uuid
from datetime import datetime

import gradio as gr
from dotenv import load_dotenv

load_dotenv()

from src.supportflow.agent import SupportAgent
from src.supportflow.database import CUSTOMERS, init_db

CUSTOMER_CHOICES = [(name, cid) for cid, name in CUSTOMERS.items()]

def workspace_id(request: gr.Request) -> str:
    seed = (request.client.host if request and request.client else "demo") + (request.headers.get("user-agent", "") if request else "")
    return "ws-" + hashlib.sha256(seed.encode()).hexdigest()[:16]

def ensure_thread(customer_id: str, ws: str, title: str = "New chat") -> str:
    con = init_db()
    tid = "THR-" + uuid.uuid4().hex[:10].upper()
    con.execute("INSERT INTO threads VALUES (?,?,?,?,?)", (tid, customer_id, ws, title, datetime.now().isoformat()))
    con.commit(); con.close()
    return tid

def thread_choices(customer_id: str, ws: str):
    con = init_db()
    rows = con.execute("SELECT thread_id,title FROM threads WHERE customer_id=? AND workspace_id=? ORDER BY created_at DESC", (customer_id, ws)).fetchall()
    con.close()
    if not rows:
        tid = ensure_thread(customer_id, ws)
        return gr.update(choices=[(tid, tid)], value=tid)
    return gr.update(choices=[(r["title"] or r["thread_id"], r["thread_id"]) for r in rows], value=rows[0]["thread_id"])

def load_history(customer_id: str, thread_id: str, ws: str):
    con = init_db(); rows = con.execute("SELECT role,content FROM messages WHERE thread_id=? AND customer_id=? ORDER BY id ASC LIMIT 200", (thread_id, customer_id)).fetchall(); con.close()
    return [{"role": r["role"], "content": r["content"]} for r in rows]

def send(customer_id, thread_id, message, ws):
    if not message.strip():
        return load_history(customer_id, thread_id, ws), ""
    if not ws:
        ws = "ws-fly-default"
    if not thread_id:
        thread_id = ensure_thread(customer_id, ws)
    con = init_db(); owner = con.execute("SELECT customer_id FROM threads WHERE thread_id=?", (thread_id,)).fetchone(); con.close()
    if owner and owner["customer_id"] != customer_id:
        return [], "Access denied"
    result = SupportAgent(workspace_id=ws).run(customer_id, thread_id, message.strip(), ws)
    hist = load_history(customer_id, thread_id, ws)
    latest = result["recent_messages"][-1]["content"]
    if not hist or hist[-1].get("content") != latest:
        hist.append({"role": "assistant", "content": latest})
    return hist, ""

def inspector(customer_id, thread_id, ws):
    con = init_db(); row = con.execute("SELECT state_json FROM checkpoints WHERE thread_id=? AND workspace_id=?", (thread_id, ws)).fetchone(); con.close()
    if not row:
        return f"Thread: {thread_id}\nTurns: 0\nCompactions: 0\nSummary: —\nCritical facts: —\nRecent tools: —\nTokens: 0 (estimated)\nCost: R$0.00 equivalent\nLatency: 0 ms"
    import json
    s = json.loads(row["state_json"])
    tools = "\n".join(f"- {x['tool']}: {x['status']} ({x['latency_ms']} ms)" for x in s["latest_tool_calls"][:5]) or "—"
    return "\n".join([
        f"Thread: {thread_id}", f"Turns: {s['turn_count']}", f"Compactions: {s['compaction_count']}",
        f"Summary: {s['summary'] or '—'}", f"Critical facts: {json.dumps(s['verified_facts'], ensure_ascii=False)}",
        f"Recent tool calls:\n{tools}", f"Tokens: {s['usage']['input_tokens']} in / {s['usage']['output_tokens']} out",
        f"Estimated equivalent paid cost: ${s['estimated_cost_usd']:.6f}", f"Latency: {s['latency_ms']} ms",
    ])

def load_fixture(customer_id, thread_id, ws):
    con = init_db(); existing = con.execute("SELECT COUNT(*) FROM messages WHERE thread_id=?", (thread_id,)).fetchone()[0]; con.close()
    if existing:
        return load_history(customer_id, thread_id, ws), "Fixture skipped: thread already has messages"
    agent = SupportAgent(workspace_id=ws)
    for i in range(35):
        message = "ORD-001" if i == 33 else ("track the order please" if i % 7 == 0 else f"I need general support about my delivery, turn {i+1}")
        agent.run(customer_id, thread_id, message, ws)
    return load_history(customer_id, thread_id, ws), "Loaded deterministic 35-turn fixture"

def reset_workspace(customer_id, thread_id, ws):
    con = init_db()
    con.execute("DELETE FROM refunds WHERE customer_id=?", (customer_id,))
    con.execute("DELETE FROM tickets WHERE customer_id=? AND thread_id=?", (customer_id, thread_id))
    con.execute("DELETE FROM checkpoints WHERE thread_id=? AND workspace_id=?", (thread_id, ws))
    con.execute("DELETE FROM messages WHERE thread_id=? AND customer_id=?", (thread_id, customer_id))
    con.commit(); con.close()
    return [], "Reset only the current workspace/thread"

with gr.Blocks(title="SupportFlow AI") as demo:
    gr.Markdown("# SupportFlow AI\n**Demo identities only — this is not production authentication.**")
    ws = gr.State("")
    with gr.Row():
        customer = gr.Dropdown(CUSTOMER_CHOICES, value="CUS-001", label="Customer")
        thread = gr.Dropdown(label="Conversation")
        new_chat = gr.Button("New chat")
    chat = gr.Chatbot(label="Chat history", height=430, type="messages")
    message = gr.Textbox(label="Message", placeholder="Ask about orders or refunds")
    send_button = gr.Button("Send", variant="primary")
    fixture_button = gr.Button("Load 35-turn conversation")
    reset_button = gr.Button("Safe demo reset")
    with gr.Row():
        inspector_box = gr.Textbox(label="Agent inspector", lines=14)
        ticket_box = gr.Textbox(label="Escalation tickets", lines=14)

    def initialize(request: gr.Request):
        wid = workspace_id(request)
        return wid, thread_choices("CUS-001", wid)

    demo.load(initialize, outputs=[ws, thread])
    customer.change(lambda c, w: thread_choices(c, w), [customer, ws], thread)
    new_chat.click(lambda c, w: thread_choices(c, w), [customer, ws], thread)
    send_button.click(send, [customer, thread, message, ws], [chat, message]).then(lambda c,t,w: inspector(c,t,w), [customer,thread,ws], inspector_box)
    message.submit(send, [customer, thread, message, ws], [chat, message]).then(lambda c,t,w: inspector(c,t,w), [customer,thread,ws], inspector_box)
    thread.change(lambda c,t,w: load_history(c,t,w), [customer,thread,ws], chat)
    fixture_button.click(load_fixture, [customer,thread,ws], [chat, ticket_box]).then(lambda c,t,w: inspector(c,t,w), [customer,thread,ws], inspector_box)
    reset_button.click(reset_workspace, [customer,thread,ws], [chat, ticket_box])

if __name__ == "__main__":
    init_db()
    demo.launch(server_name="0.0.0.0", server_port=int(os.getenv("PORT", "7860")))
