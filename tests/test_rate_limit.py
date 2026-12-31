import httpx
import pytest
from starlette.responses import PlainTextResponse

from dolar_ar_mcp.rate_limit import RateLimit, requests_per_minute
from dolar_ar_mcp.server import create_app
from dolar_ar_mcp.sources import Sources


class Clock:
    now = 0.0

    def __call__(self):
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def send(clock):
    app = RateLimit(PlainTextResponse("ok"), limit=2, clock=clock)

    async def send(address="192.0.2.1", forwarded=None):
        headers = {"x-vercel-forwarded-for": forwarded} if forwarded else {}
        transport = httpx.ASGITransport(app, client=(address, 1234))
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.get("/", headers=headers)

    return send


async def test_rejects_requests_over_the_limit_until_the_window_ends(send, clock):
    assert [(await send()).status_code for _ in range(2)] == [200, 200]
    clock.now = 45
    rejected = await send()
    assert rejected.status_code == 429
    assert rejected.headers["retry-after"] == "15"
    clock.now = 60
    assert (await send()).status_code == 200


async def test_counts_each_address_separately(send):
    for _ in range(3):
        last = await send("192.0.2.1")
    assert last.status_code == 429
    assert (await send("192.0.2.2")).status_code == 200


async def test_a_made_up_header_does_not_avoid_the_limit(send, monkeypatch):
    monkeypatch.delenv("VERCEL", raising=False)
    codes = [(await send(forwarded=f"198.51.100.{n}")).status_code for n in range(3)]
    assert codes == [200, 200, 429]


async def test_uses_the_address_vercel_reports(send, monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    codes = [(await send(forwarded="198.51.100.1")).status_code for _ in range(3)]
    assert codes == [200, 200, 429]
    assert (await send(forwarded="198.51.100.2")).status_code == 200


async def test_the_http_server_applies_the_configured_limit(apis, monkeypatch):
    monkeypatch.setenv("MCP_RATE_LIMIT_PER_MINUTE", "1")
    app = create_app(Sources(httpx.MockTransport(apis)))
    request = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    headers = {"Accept": "application/json, text/event-stream"}
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://localhost:8000", headers=headers
        ) as client,
    ):
        codes = [(await client.post("/mcp", json=request)).status_code for _ in range(2)]
    assert codes == [200, 429]


@pytest.mark.parametrize("value", ["0", "-1", "many", ""])
def test_rejects_an_invalid_limit(monkeypatch, value):
    monkeypatch.setenv("MCP_RATE_LIMIT_PER_MINUTE", value)
    with pytest.raises(ValueError, match="above zero"):
        requests_per_minute()
