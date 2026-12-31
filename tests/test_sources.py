import httpx

from dolar_ar_mcp.sources import RATES_TTL, Sources


async def test_reuses_recent_answers(apis):
    now = 0.0
    sources = Sources(httpx.MockTransport(apis), clock=lambda: now)
    await sources.dollars()
    await sources.dollars()
    assert len(apis.calls) == 1
    now = RATES_TTL
    await sources.dollars()
    assert len(apis.calls) == 2
