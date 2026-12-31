"""The tools the model sees, and the two ways to run the server."""

import asyncio
import os
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime
from typing import Annotated

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from pydantic import Field
from starlette.applications import Starlette

from dolar_ar_mcp import calculations
from dolar_ar_mcp.models import (
    CryptoRate,
    DollarRate,
    DollarType,
    HistoricalRate,
    InflationAdjustment,
    Operation,
    RouteComparison,
    Stablecoin,
)
from dolar_ar_mcp.rate_limit import RateLimit, requests_per_minute
from dolar_ar_mcp.sources import NotFoundError, SourceError, Sources

INSTRUCTIONS = """\
Public data from Argentina: dollar rates, crypto prices and inflation.
People often ask in Argentine Spanish. "Luca" means 1,000 pesos ("200 lucas" is 200000), "palo" \
means 1,000,000 pesos, and "verdes" are dollars. In "$500.000" the dot separates thousands and \
"$" means pesos.
Answer in the language of the question and say when the data is from. This is not financial advice.\
"""

READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=True)

Month = Annotated[str, Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$", description="Month, as YYYY-MM")]
Amount = Annotated[float, Field(gt=0, le=1e15, allow_inf_nan=False)]


@contextmanager
def _readable_errors() -> Iterator[None]:
    """Gives the model a reason it can pass on to the person."""
    try:
        yield
    except (SourceError, ValueError) as error:
        raise ToolError(str(error)) from error


def create_server(sources: Sources | None = None) -> MCPServer:
    data = sources or Sources()
    server = MCPServer("dolar-ar-mcp", version="0.1.0", instructions=INSTRUCTIONS)

    @server.tool(annotations=READ_ONLY)
    async def get_dollar_rates(
        types: Annotated[
            list[DollarType] | None,
            Field(description="Which dollars to return. All of them by default"),
        ] = None,
    ) -> list[DollarRate]:
        """Current dollar rates in Argentina: official, MEP, CCL, blue, card and others."""
        with _readable_errors():
            rates = await data.dollars()
        missing = set(types or []) - {rate.type for rate in rates}
        if missing or not rates:
            names = ", ".join(sorted(missing)) or "any dollar"
            raise ToolError(f"The source has no current rate for: {names}.")
        return [rate for rate in rates if not types or rate.type in types]

    @server.tool(annotations=READ_ONLY)
    async def get_crypto_rates(
        coin: Stablecoin = "USDT",
        include_p2p: Annotated[
            bool, Field(description="Include person-to-person markets, such as Binance P2P")
        ] = False,
    ) -> list[CryptoRate]:
        """USDT or USDC price in pesos on each app, from the cheapest to the most expensive to buy.

        Leaves out empty prices and prices older than one hour.
        """
        with _readable_errors():
            rates = await data.crypto(coin)
        usable = calculations.usable_crypto(rates, datetime.now(UTC), include_p2p=include_p2p)
        return sorted(usable, key=lambda rate: rate.sell)

    @server.tool(annotations=READ_ONLY)
    async def compare_routes(
        amount: Annotated[
            Amount, Field(description="Pesos when the operation is buy; dollars when it is sell")
        ],
        operation: Annotated[
            Operation, Field(description="buy: from pesos to dollars. sell: from dollars to pesos")
        ] = "buy",
        broker_fee_pct: Annotated[
            float, Field(ge=0, le=10, description="Total broker fee for MEP and CCL, in %")
        ] = 0.5,
        include_p2p: Annotated[
            bool, Field(description="Include person-to-person markets, such as Binance P2P")
        ] = False,
    ) -> RouteComparison:
        """Compares what you receive through each route when changing pesos to dollars, or back.

        Use it when someone asks how to buy or sell dollars, or which way pays more. Covers the
        official, MEP, CCL and USDT routes. Leaves out the blue rate, which is an informal market.
        """
        dollars, crypto = await asyncio.gather(
            data.dollars(), data.crypto("USDT"), return_exceptions=True
        )
        notes = [
            f"MEP and CCL include an assumed {broker_fee_pct:g}% fee, which depends on the broker.",
            "Withdrawal and transfer costs are not included.",
            "Routes do not pay out the same thing: check `receives` before choosing.",
            "Limits or waiting periods may apply when combining routes, so confirm them first.",
        ]
        if isinstance(dollars, BaseException):
            if not isinstance(dollars, SourceError):
                raise dollars
            notes.insert(0, f"Official, MEP and CCL are missing: {dollars}.")
            dollars = []
        else:
            missing = calculations.RECEIVES.keys() - {rate.type for rate in dollars}
            if missing:
                notes.insert(0, f"No current rate for: {', '.join(sorted(missing))}.")
        if isinstance(crypto, BaseException):
            if not isinstance(crypto, SourceError):
                raise crypto
            notes.insert(0, f"USDT is missing: {crypto}.")
            crypto = []

        usable = calculations.usable_crypto(crypto, datetime.now(UTC), include_p2p=include_p2p)
        if crypto and not usable:
            notes.insert(0, "USDT is missing: there are no recent prices.")
        routes = calculations.build_routes(amount, operation, dollars, usable, broker_fee_pct)
        if not routes:
            raise ToolError("No rate source is responding. Try again later.")
        buying = operation == "buy"
        return RouteComparison(
            operation=operation,
            amount=amount,
            amount_currency="ARS" if buying else "USD",
            result_currency="USD" if buying else "ARS",
            routes=routes,
            notes=notes,
        )

    @server.tool(annotations=READ_ONLY)
    async def get_historical_rate(
        type: DollarType,
        day: Annotated[date, Field(description="Date, as YYYY-MM-DD")],
    ) -> HistoricalRate:
        """Rate of one type of dollar on a past date."""
        try:
            with _readable_errors():
                return await data.historical(type, day)
        except ToolError as error:
            if isinstance(error.__cause__, NotFoundError):
                raise ToolError(f"There is no {type.value} dollar rate for {day}.") from error
            raise

    @server.tool(annotations=READ_ONLY)
    async def adjust_for_inflation(
        amount: Annotated[Amount, Field(description="Amount in pesos of the starting month")],
        from_month: Month,
        to_month: Annotated[
            Month | None, Field(description="YYYY-MM. The latest published month by default")
        ] = None,
    ) -> InflationAdjustment:
        """Updates an amount in pesos for inflation (CPI) from one month to another.

        Use it to find what an old salary, rent or price would be today.
        """
        with _readable_errors():
            inflation = await data.inflation()
            if not inflation:
                raise SourceError("No inflation data is available")
            last = max(entry.month for entry in inflation)
            return calculations.adjust_for_inflation(
                amount, from_month, to_month or last, inflation
            )

    return server


def allowed_hosts() -> list[str]:
    """Host names the HTTP server answers to."""
    configured = os.environ.get("MCP_ALLOWED_HOSTS", "").split(",")
    vercel = [
        os.environ.get(name, "")
        for name in ("VERCEL_URL", "VERCEL_BRANCH_URL", "VERCEL_PROJECT_PRODUCTION_URL")
    ]
    hosts = [host.strip() for host in [*configured, *vercel] if host.strip()]
    return ["localhost:*", "127.0.0.1:*", *hosts]


def create_app(sources: Sources | None = None) -> Starlette:
    """The HTTP version. It keeps no sessions, so it can run on serverless functions."""
    app = create_server(sources).streamable_http_app(
        stateless_http=True,
        json_response=True,
        transport_security=TransportSecuritySettings(allowed_hosts=allowed_hosts()),
    )
    app.add_middleware(RateLimit, limit=requests_per_minute())
    return app


def main() -> None:
    """The local version, used by Claude Desktop and Claude Code."""
    create_server().run()
