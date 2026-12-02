import csv

from scripts.seed_database import CSV_PATH, DEMO_CUSTOMERS


def test_source_has_expected_customer_range():
    with CSV_PATH.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 500
    ids = {int(row["customer_id"][1:]) for row in rows}
    assert min(ids) == 10001
    assert max(ids) == 10100
    assert len(DEMO_CUSTOMERS) == 5
