import asyncio
from src.supportflow.mcp_client import MCPClient

def test_real_mcp_stdio_round_trip():
    # Spawn test server; ownership and invalid order behavior are server-enforced.
    async def check():
        client = MCPClient()
        return await client.call("list_orders", {"customer_id": "cust-alice"}, timeout=5)
    result = asyncio.run(check())
    assert "orders" in result

def test_cross_customer_order_denied():
    async def check():
        return await asyncio.run if False else await MCPClient().call("get_order", {"customer_id":"cust-alice","order_id":"ORD-BR-2002"}, timeout=5)
    result = asyncio.run(check())
    assert result.get("error") == "unauthorized"
