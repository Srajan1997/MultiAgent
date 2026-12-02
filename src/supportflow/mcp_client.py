import asyncio
import json
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parents[2]


class MCPClient:
    def __init__(self):
        self.params = StdioServerParameters(
            command=sys.executable,
            args=[str(ROOT / "mcp_server" / "server.py")],
            cwd=str(ROOT),
        )

    @asynccontextmanager
    async def session(self):
        async with (
            stdio_client(self.params) as (read, write),
            ClientSession(read, write) as session,
        ):
            await session.initialize()
            yield session

    async def call(self, name: str, arguments: dict, timeout: float = 5.0):
        async with asyncio.timeout(timeout):
            async with self.session() as session:
                result = await session.call_tool(name, arguments=arguments)
                if result.structuredContent:
                    return dict(result.structuredContent)
                text = "".join(getattr(item, "text", "") for item in result.content)
                return json.loads(text) if text else {"success": True}
