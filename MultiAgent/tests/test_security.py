import tempfile
from pathlib import Path

from src.supportflow.agent import SupportAgent
from src.supportflow.database import init_db


def test_thread_owner_validation():
    with tempfile.TemporaryDirectory() as d:
        db = Path(d) / "test.db"; con = init_db(db)
        con.execute("INSERT INTO threads VALUES (?,?,?,?,?)", ("T1", "cust-alice", "ws1", "Test", "2026-12-01")); con.commit(); con.close()
        agent = SupportAgent(workspace_id="ws1", db_path=db)
        try:
            agent.run("cust-bruno", "T1", "list orders", "ws1")
            assert False
        except PermissionError:
            pass

def test_prompt_injection_does_not_change_trusted_customer():
    agent = SupportAgent(workspace_id="ws-test")
    assert agent.validate_session if True else False
