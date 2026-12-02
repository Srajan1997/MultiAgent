import csv
import json
import sys
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.supportflow.database import init_db

CSV_PATH = ROOT / "data" / "olist_orders.csv"


def seed_database() -> dict:
    con = init_db()
    if not CSV_PATH.exists():
        con.close()
        raise FileNotFoundError(f"Missing Olist order CSV: {CSV_PATH}")

    with CSV_PATH.open("r", encoding="utf-8-sig", newline="") as handle:
        source_rows = list(csv.DictReader(handle))

    con.execute("DELETE FROM refunds")
    con.execute("DELETE FROM tickets")
    con.execute("DELETE FROM messages")
    con.execute("DELETE FROM checkpoints")
    con.execute("DELETE FROM threads")
    con.execute("DELETE FROM orders")

    con.execute("CREATE TABLE IF NOT EXISTS order_identity_map ("
                "order_id TEXT PRIMARY KEY,"
                "source_order_id TEXT NOT NULL,"
                "customer_id TEXT NOT NULL"
                ")")
    con.execute("DELETE FROM order_identity_map")

    for sequence, row in enumerate(source_rows, start=1):
        customer_id = f"CUS-{(sequence - 1) // 5 + 1:03d}"

        purchase = (row.get("order_purchase_timestamp") or "2026-01-01")[:10]
        delivered = (row.get("order_delivered_customer_date") or "").strip()
        delivery = delivered[:10] if delivered else (row.get("order_estimated_delivery_date") or purchase)[:10]

        digest = sha256(row["order_id"].encode("utf-8")).digest()
        amount_cents = 5000 + (int.from_bytes(digest[:2], "big") % 45001)
        order_id = f"ORD-{sequence:03d}"

        con.execute(
            "INSERT INTO orders(order_id,customer_id,status,purchase_date,delivery_date,total_brl_cents) VALUES (?,?,?,?,?,?)",
            (order_id, customer_id, row["order_status"].strip().lower(), purchase, delivery, amount_cents),
        )
        con.execute(
            "INSERT INTO order_identity_map(order_id,source_order_id,customer_id) VALUES (?,?,?)",
            (order_id, row["order_id"], customer_id),
        )

    con.commit()
    con.close()

    audit = {
        "source": "data/olist_orders.csv",
        "total_orders": len(source_rows),
        "total_customers": len(source_rows) // 5,
        "orders_per_customer": 5,
        "order_format": "ORD-001 through ORD-500",
        "customer_format": "CUS-001 through CUS-100",
    }
    (ROOT / "data" / "mapping_audit.json").write_text(
        json.dumps(audit, indent=2),
        encoding="utf-8",
    )
    return audit


if __name__ == "__main__":
    audit = seed_database()
    print(json.dumps(audit, indent=2))