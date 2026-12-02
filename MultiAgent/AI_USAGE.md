# AI Usage

## Tools used
- GitHub Copilot implementation assistance
- VS Code terminal for environment setup, dependency installation, seeding, tests, and runtime checks
- LangGraph/FastMCP/Pydantic/pytest libraries in the implementation

## Observed implementation mistakes corrected
1. A malformed SQLite `NOT NOT NULL` constraint caused database initialization to fail; it was corrected to `NOT NULL`.
2. Direct script execution lacked the repository on `sys.path`; `scripts/seed_database.py` now inserts the root explicitly.
3. The reason node contained a syntactically malformed nested conditional expression for refund confirmation; it was replaced with explicit assignments.

No real model provider calls were made; no AI-generated performance claim is present.
