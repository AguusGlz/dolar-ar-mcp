import httpx
import pytest

from dolar_ar_mcp.server import create_app
from dolar_ar_mcp.sources import Sources

REQUEST = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "tools/call",
    "params": {"name": "get_dollar_rates", "arguments": {"types": ["mep"]}},
}
HEADERS = {"Accept": "application/json, text/event-stream"}


@pytest.mark.parametrize(
    ("host", "status"), [("my-mcp.example.com", 200), ("other.example.com", 421)]
)
async def test_only_answers_to_known_hosts(apis, monkeypatch, host, status):
    monkeypatch.setenv("MCP_ALLOWED_HOSTS", "my-mcp.example.com")
    app = create_app(Sources(httpx.MockTransport(apis)))
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url=f"https://{host}", headers=HEADERS
        ) as client,
    ):
        response = await client.post("/mcp", json=REQUEST)
    assert response.status_code == status
    if status == 200:
        assert "1100" in response.text
