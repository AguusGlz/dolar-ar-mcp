import time
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from mcp import Client
from mcp.server.mcpserver import MCPServer

from dolar_ar_mcp.server import create_server
from dolar_ar_mcp.sources import Sources

UPDATED = "2026-12-30T21:00:00.000Z"


def dollar(casa: str, compra: float, venta: float) -> dict[str, Any]:
    return {"casa": casa, "compra": compra, "venta": venta, "fechaActualizacion": UPDATED}


class FakeApis:
    """Answers like the public APIs. Each test can change one or take it down."""

    def __init__(self) -> None:
        now = int(time.time())
        self.down: set[str] = set()
        self.calls: list[str] = []
        self.responses: dict[str, Any] = {
            "/v1/dolares": [
                dollar("oficial", 900, 1000),
                dollar("bolsa", 1090, 1100),
                dollar("contadoconliqui", 1190, 1200),
                dollar("blue", 940, 950),
                dollar("unknown", 1, 1),
            ],
            "/api/usdt/ars/1": {
                "expensive": {"totalAsk": 1300, "totalBid": 1210, "time": now},
                "cheap": {"totalAsk": 1250, "totalBid": 1200, "time": now},
                "old": {"totalAsk": 500, "totalBid": 5000, "time": now - 86400},
                "empty": {"totalAsk": 0, "totalBid": 1400, "time": now},
                "binancep2p": {"totalAsk": 1240, "totalBid": 1235, "time": now},
            },
            "/v1/cotizaciones/dolares/bolsa/2026/12/01": {
                "casa": "bolsa",
                "compra": 1080,
                "venta": 1085,
                "fecha": "2026-12-01",
            },
            "/v1/finanzas/indices/inflacion": [
                {"fecha": "2026-08-31", "valor": 50},
                {"fecha": "2026-09-30", "valor": 10},
                {"fecha": "2026-10-31", "valor": 20},
                {"fecha": "2026-11-30", "valor": 5},
            ],
        }

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request.url.path)
        if request.url.host in self.down:
            raise httpx.ConnectError("no connection")
        if request.url.path not in self.responses:
            return httpx.Response(404)
        return httpx.Response(200, json=self.responses[request.url.path])


@pytest.fixture
def apis() -> FakeApis:
    return FakeApis()


@pytest.fixture
def server(apis: FakeApis) -> MCPServer:
    return create_server(Sources(httpx.MockTransport(apis)))


@pytest.fixture
def call(server: MCPServer) -> Callable[..., Any]:
    async def _call(tool: str, **arguments: Any) -> Any:
        async with Client(server) as client:
            result = await client.call_tool(tool, arguments)
        assert not result.is_error, result.content
        data = result.structured_content
        return data["result"] if isinstance(data, dict) and set(data) == {"result"} else data

    return _call


@pytest.fixture
def fail(server: MCPServer) -> Callable[..., Any]:
    async def _fail(tool: str, **arguments: Any) -> str:
        async with Client(server) as client:
            result = await client.call_tool(tool, arguments)
        assert result.is_error
        return str(result.content[0].text)  # type: ignore[union-attr]

    return _fail
