"""FastMCP stdio server with authoritative SQLite business transactions."""
import os
from datetime import UTC, date, datetime
from pathlib import Path
from uuid import uuid4

from fastmcp import FastMCP
from pydantic import BaseModel, Field

import sqlite3

ROOT = Path(__file__).resolve().parents[1]
DB = Path(os.getenv("SUPPORTFLOW_DB", str(ROOT / "data" / "supportflow.db")))
mcp = FastMCP("SupportFlow MCP")

class OrderArgs(BaseModel):
    customer_id: str = Field(min_length=1, max_length=80)

class SingleOrderArgs(OrderArgs):
    order_id: str = Field(pattern=r"^[A-Za-z0-9_-]{3,80}$")

class RefundArgs(SingleOrderArgs):
    amount_brl: float = Field(gt=0, le=500)
    confirmed: bool

class TicketArgs(OrderArgs):
    thread_id: str = Field(min_length=1, max_length=80)
    category: str = Field(pattern=r"^[a-z_]{3,40}$")
    description: str = Field(min_length=1, max_length=1000)

def con():
    c = sqlite3.connect(DB, timeout=5)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    c.execute("BEGIN")
    return c

def own(c, customer_id, order_id):
    row = c.execute("SELECT * FROM orders WHERE order_id=?", (order_id,)).fetchone()
    if not row:
        return None, {"error": "invalid_order", "message": "Order not found"}
    if row["customer_id"] != customer_id:
        return None, {"error": "unauthorized", "message": "Order belongs to another customer"}
    return row, None

@mcp.tool()
def list_orders(customer_id: str) -> dict:
    c = con()
    try:
        rows = c.execute("SELECT order_id,status,purchase_date,delivery_date,total_brl_cents FROM orders WHERE customer_id=?", (customer_id,)).fetchall()
        result_rows = [dict(r) for r in rows]
        c.commit()
        return {"orders": result_rows[:50], "count": len(result_rows), "truncated": len(result_rows) > 50}
    finally:
        c.close()

@mcp.tool()
def get_order(customer_id: str, order_id: str) -> dict:
    c = con()
    try:
        _row, err = own(c, customer_id, order_id)
        c.commit()
        if err:
            return err
        return {"order": dict(_row)}
    finally:
        c.close()

@mcp.tool()
def check_refund_eligibility(customer_id: str, order_id: str) -> dict:
    c = con()
    try:
        row, err = own(c, customer_id, order_id)
        if err:
            c.commit(); return err
        existing = c.execute("SELECT refund_id,status FROM refunds WHERE order_id=?", (order_id,)).fetchone()
        if existing:
            c.commit(); return {"eligible": False, "reason": "duplicate_refund", "refund": dict(existing)}
        purchase = date.fromisoformat(row["purchase_date"])
        within = (date.today() - purchase).days <= 30
        eligible = within and row["status"] == "delivered" and row["total_brl_cents"] <= 50000
        reason = None
        if row["status"] != "delivered": reason = "not_delivered"
        elif not within: reason = "expired_refund_window"
        elif row["total_brl_cents"] > 50000: reason = "amount_limit"
        c.commit()
        return {"eligible": eligible, "reason": reason, "amount_brl": row["total_brl_cents"] / 100}
    finally:
        c.close()

@mcp.tool()
def get_refund_status(customer_id: str, order_id: str) -> dict:
    c = con()
    try:
        _row, err = own(c, customer_id, order_id)
        if err:
            c.commit(); return err
        refund = c.execute("SELECT * FROM refunds WHERE order_id=?", (order_id,)).fetchone()
        c.commit()
        return {"status": "none" if not refund else refund["status"], "refund": None if not refund else dict(refund)}
    finally:
        c.close()

@mcp.tool()
def issue_refund(customer_id: str, order_id: str, amount_brl: float, confirmed: bool) -> dict:
    if not confirmed:
        return {"error": "confirmation_required", "message": "Explicit confirmation is required"}
    c = con()
    try:
        row, err = own(c, customer_id, order_id)
        if err:
            c.rollback(); return err
        cents = round(amount_brl * 100)
        existing = c.execute("SELECT * FROM refunds WHERE order_id=?", (order_id,)).fetchone()
        if existing:
            c.rollback(); return {"error": "duplicate_refund", "refund": dict(existing)}
        if row["status"] != "delivered":
            c.rollback(); return {"error": "not_delivered"}
        purchase = date.fromisoformat(row["purchase_date"])
        if (date.today() - purchase).days > 30:
            c.rollback(); return {"error": "expired_refund_window"}
        if cents > 50000 or cents > row["total_brl_cents"]:
            c.rollback(); return {"error": "amount_limit"}
        refund_id = "RFD-" + uuid4().hex[:10].upper()
        c.execute("INSERT INTO refunds VALUES (?,?,?,?,?,?)", (refund_id, order_id, customer_id, cents, "issued", datetime.now(UTC).isoformat()))
        c.commit()
        return {"success": True, "refund_id": refund_id, "order_id": order_id, "amount_brl": cents / 100}
    except sqlite3.Error:
        c.rollback()
        raise
    finally:
        c.close()

@mcp.tool()
def create_support_ticket(customer_id: str, thread_id: str, category: str, description: str) -> dict:
    c = con()
    try:
        if not c.execute("SELECT 1 FROM threads WHERE thread_id=? AND customer_id=?", (thread_id, customer_id)).fetchone():
            c.rollback(); return {"error": "unauthorized", "message": "Thread belongs to another customer"}
        ticket_id = "TKT-" + uuid4().hex[:10].upper()
        c.execute("INSERT INTO tickets VALUES (?,?,?,?,?,?,?)", (ticket_id, customer_id, thread_id, category, description[:1000], "open", datetime.now(UTC).isoformat()))
        c.commit()
        return {"success": True, "ticket_id": ticket_id, "status": "open"}
    finally:
        c.close()

if __name__ == "__main__":
    mcp.run(transport="stdio")
