import tempfile
from pathlib import Path

from src.supportflow.agent import SupportAgent
from src.supportflow.database import init_db


def test_memory_compaction_and_verified_facts():
    with tempfile.TemporaryDirectory() as d:
        db = Path(d) / "test.db"
        con = init_db(db)
        con.execute("INSERT INTO threads VALUES (?,?,?,?,?)", ("T1", "cust-alice", "ws1", "Test", "2026-12-01")); con.commit(); con.close()
        state = SupportAgent(workspace_id="ws1", db_path=db)
        from src.supportflow.models import AgentState
        s = AgentState(customer_id="cust-alice", thread_id="T1", turn_count=13)
        s.recent_messages = [{"role":"user","content":f"Please discuss ORD-AL-1001 turn {i}"} for i in range(14)]
        out = state.compact(s)
        assert out.compaction_count == 1
        assert len(out.recent_messages) == 12
        assert "ORD-AL-1001" in out.summary
