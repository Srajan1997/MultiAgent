"""Olist ingestion.

If Olist CSV files are placed in datasets/olist/, relevant order/customer/item
columns are normalized into the local synthetic-compatible orders table.
No Kaggle credentials are required and no external data is claimed unless found.
"""
import csv
from pathlib import Path

from src.supportflow.database import init_db

FOLDER = Path("datasets/olist")

def run() -> int:
    con = init_db()
    count = 0
    orders_file = FOLDER / "olist_orders_dataset.csv"
    if not orders_file.exists():
        con.close()
        print("No Olist CSV present; use scripts/seed_database.py")
        return 0
    customers = {}
    customer_file = FOLDER / "olist_customers_dataset.csv"
    if customer_file.exists():
        with customer_file.open(encoding="utf-8") as f:
            for row in csv.DictReader(f):
                customers[row["customer_id"]] = row["customer_unique_id"]
    with orders_file.open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            oid = row["order_id"]
            customer_ref = customers.get(row["customer_id"])
            if not customer_ref:
                continue
            con.execute("INSERT OR IGNORE INTO orders VALUES (?,?,?,?,?,?)", (
                oid, f"olist-{customer_ref[:20]}", row["order_status"],
                row["order_purchase_timestamp"][:10],
                (row["order_delivered_customer_date"] or row["order_estimated_delivery_date"])[0:10],
                0,
            ))
            count += 1
    con.commit(); con.close()
    print(f"Ingested {count} Olist order records")
    return count

if __name__ == "__main__":
    run()
