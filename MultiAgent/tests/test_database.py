import tempfile
from pathlib import Path

from src.supportflow.database import init_db


def test_seed_and_refund_uniqueness():
    with tempfile.TemporaryDirectory() as d:
        db = Path(d) / "test.db"
        con = init_db(db)
        con.execute("INSERT INTO orders VALUES (?,?,?,?,?,?)", ("ORD-X1", "cust-alice", "delivered", "2026-11-01", "2026-11-02", 10000))
        con.execute("INSERT INTO refunds VALUES (?,?,?,?,?,?)", ("R1", "ORD-X1", "cust-alice", 10000, "issued", "2026-12-01"))
        con.commit()
        try:
            con.execute("INSERT INTO refunds VALUES (?,?,?,?,?,?)", ("R2", "ORD-X1", "cust-alice", 10000, "issued", "2026-12-01"))
            assert False, "duplicate refund allowed"
        except con.IntegrityError:
            pass
        con.close()
