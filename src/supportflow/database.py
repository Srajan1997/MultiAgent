import os
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DB_PATH = Path(os.getenv("SUPPORTFLOW_DB", str(ROOT / "data" / "supportflow.db")))

CUSTOMERS = {
    "cust-alice": "Alice Santos",
    "cust-bruno": "Bruno Oliveira",
    "cust-camila": "Camila Lima",
    "cust-diego": "Diego Pereira",
    "cust-elena": "Elena Rocha",
}

def connect(db_path: str | Path | None = None) -> sqlite3.Connection:
    path = Path(db_path or DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path, timeout=5)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    con.execute("PRAGMA journal_mode=WAL")
    return con

def init_db(db_path: str | Path | None = None) -> sqlite3.Connection:
    con = connect(db_path)
    con.executescript("""
    CREATE TABLE IF NOT EXISTS orders (
      order_id TEXT PRIMARY KEY, customer_id TEXT NOT NULL,
      status TEXT NOT NULL, purchase_date TEXT NOT NULL,
      delivery_date TEXT NOT NULL, total_brl_cents INTEGER NOT NULL
    );
    CREATE TABLE IF NOT EXISTS refunds (
      refund_id TEXT PRIMARY KEY, order_id TEXT NOT NULL UNIQUE,
      customer_id TEXT NOT NULL, amount_brl_cents INTEGER NOT NULL,
      status TEXT NOT NULL, created_at TEXT NOT NULL,
      FOREIGN KEY(order_id) REFERENCES orders(order_id)
    );
    CREATE TABLE IF NOT EXISTS tickets (
      ticket_id TEXT PRIMARY KEY, customer_id TEXT NOT NULL,
      thread_id TEXT NOT NULL, category TEXT NOT NULL,
      description TEXT NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS threads (
      thread_id TEXT PRIMARY KEY, customer_id TEXT NOT NULL,
      workspace_id TEXT NOT NULL, title TEXT NOT NULL, created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS messages (
      id INTEGER PRIMARY KEY AUTOINCREMENT, thread_id TEXT NOT NULL,
      customer_id TEXT NOT NULL, role TEXT NOT NULL, content TEXT NOT NULL,
      turn INTEGER NOT NULL, created_at TEXT NOT NULL,
      FOREIGN KEY(thread_id) REFERENCES threads(thread_id)
    );
    CREATE TABLE IF NOT EXISTS checkpoints (
      thread_id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL,
      state_json TEXT NOT NULL, updated_at TEXT NOT NULL
    );
    """)
    con.commit()
    return con
