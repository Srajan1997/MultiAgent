import csv
import sys
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.supportflow.database import init_db

DEMO_CUSTOMERS = (
    "cust-alice",
    "cust-bruno",
    "cust-camila",
    "cust-diego",
    "cust-elena",
)
CSV_PATH = ROOT / "data" / "olist_orders.csv"

con = init_db()
if not CSV_PATH.exists():
    con.close()
    raise FileNotFoundError(f"Missing Olist order CSV: {CSV_PATH}")

with CSV_PATH.open("r", encoding="utf-8-sig", newline="") as handle:
    source_rows = list(csv.DictReader(handle))

orders = []
for row in source_rows:
    customer_key = row["customer_id"]
    try:
        number = int(customer_key.removeprefix("c"))
        index = min(4, max(0, (number - 10001) // 20))
        demo_customer = DEMO_CUSTOMERS[index]
    except (TypeError, ValueError):
        digest = sha256(customer_key.encode("utf-8")).digest()
        demo_customer = DEMO_CUSTOMERS[digest[0] % len(DEMO_CUSTOMERS)]

    purchase = (row.get("order_purchase_timestamp") or "2026-01-01")[:10]
    delivered = (row.get("order_delivered_customer_date") or "").strip()
    delivery = delivered[:10] if delivered else (row.get("order_estimated_delivery_date") or purchase)[:10]

    digest = sha256(row["order_id"].encode("utf-8")).digest()
    amount_cents = 5000 + (int.from_bytes(digest[:2], "big") % 45001)

    orders.append((
        row["order_id"],
        demo_customer,
        row["order_status"].strip().lower(),
        purchase,
        delivery,
        amount_cents,
    ))

con.execute("DELETE FROM refunds")
con.execute("DELETE FROM tickets")
con.execute("DELETE FROM messages")
con.execute("DELETE FROM checkpoints")
con.execute("DELETE FROM threads")
con.execute("DELETE FROM orders")
con.executemany("INSERT INTO orders VALUES (?,?,?,?,?,?)", orders)
con.commit()
con.close()

import json

counts = {}
for _, demo_customer, _, _, _, _ in orders:
    counts[demo_customer] = counts.get(demo_customer, 0) + 1
(ROOT / "data" / "mapping_audit.json").write_text(json.dumps({
    "source": "data/olist_orders.csv",
    "total_orders": len(orders),
    "distribution": counts,
    "mapping": {
        "cust-alice": "c10001-c10020",
        "cust-bruno": "c10021-c10040",
        "cust-camila": "c10041-c10060",
        "cust-diego": "c10061-c10080",
        "cust-elena": "c10081-c10100",
    },
}, indent=2), encoding="utf-8")
print(f"Mapped {len(orders)} Olist orders to 5 demo customers")
