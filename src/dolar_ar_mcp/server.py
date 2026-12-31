"""Las tools que ve el modelo y las dos formas de correr el servidor."""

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
from dolar_ar_mcp.sources import NotFoundError, SourceError, Sources

INSTRUCTIONS = """\
Datos públicos de Argentina: dólar, cripto e inflación.
En lunfardo, una luca son 1.000 pesos, un palo es 1.000.000 y los verdes son dólares.
Al responder, aclará de cuándo es el dato. La información no es asesoramiento financiero.\
"""

READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=True)

Month = Annotated[str, Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$", description="Mes, como AAAA-MM")]
Amount = Annotated[float, Field(gt=0, le=1e15, allow_inf_nan=False)]


@contextmanager
def _readable_errors() -> Iterator[None]:
    """Le muestra al modelo un motivo que pueda contarle a la persona."""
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
            list[DollarType] | None, Field(description="Qué dólares traer. Sin esto, todos")
        ] = None,
    ) -> list[DollarRate]:
        """Cotización actual del dólar en Argentina: oficial, MEP, CCL, blue, tarjeta y otros."""
        with _readable_errors():
            rates = await data.dollars()
        missing = set(types or []) - {rate.type for rate in rates}
        if missing or not rates:
            names = ", ".join(sorted(missing)) or "ningún dólar"
            raise ToolError(f"La fuente no tiene cotización ahora para: {names}.")
        return [rate for rate in rates if not types or rate.type in types]

    @server.tool(annotations=READ_ONLY)
    async def get_crypto_rates(
        coin: Stablecoin = "USDT",
        include_p2p: Annotated[
            bool, Field(description="Sumar mercados entre personas, como Binance P2P")
        ] = False,
    ) -> list[CryptoRate]:
        """Precio de USDT o USDC en pesos en cada app, de la más barata a la más cara para comprar.

        Deja afuera los precios vacíos y los de más de una hora.
        """
        with _readable_errors():
            rates = await data.crypto(coin)
        usable = calculations.usable_crypto(rates, datetime.now(UTC), include_p2p=include_p2p)
        return sorted(usable, key=lambda rate: rate.sell)

    @server.tool(annotations=READ_ONLY)
    async def compare_routes(
        amount: Annotated[
            Amount, Field(description="Pesos si la operación es comprar; dólares si es vender")
        ],
        operation: Annotated[
            Operation, Field(description="comprar: de pesos a dólares. vender: de dólares a pesos")
        ] = "comprar",
        broker_fee_pct: Annotated[
            float, Field(ge=0, le=10, description="Comisión total del bróker para MEP y CCL, en %")
        ] = 0.5,
        include_p2p: Annotated[
            bool, Field(description="Sumar mercados entre personas, como Binance P2P")
        ] = False,
    ) -> RouteComparison:
        """Compara cuánto se recibe al pasar pesos a dólares, o al revés, por cada ruta.

        Cubre oficial, MEP, CCL y USDT. No incluye el blue porque es un mercado informal.
        """
        dollars, crypto = await asyncio.gather(
            data.dollars(), data.crypto("USDT"), return_exceptions=True
        )
        notes = [
            f"MEP y CCL incluyen una comisión supuesta de {broker_fee_pct:g} %: "
            "cambia según el bróker.",
            "No incluye costos de retiro ni de transferencia.",
            "Las rutas no entregan lo mismo: mirá `receives` antes de elegir.",
            "Puede haber límites o plazos para combinar rutas: conviene confirmarlos.",
        ]
        if isinstance(dollars, BaseException):
            if not isinstance(dollars, SourceError):
                raise dollars
            notes.insert(0, f"Faltan oficial, MEP y CCL: {dollars}.")
            dollars = []
        else:
            missing = calculations.RECEIVES.keys() - {rate.type for rate in dollars}
            if missing:
                notes.insert(0, f"Sin cotización ahora: {', '.join(sorted(missing))}.")
        if isinstance(crypto, BaseException):
            if not isinstance(crypto, SourceError):
                raise crypto
            notes.insert(0, f"Falta USDT: {crypto}.")
            crypto = []

        usable = calculations.usable_crypto(crypto, datetime.now(UTC), include_p2p=include_p2p)
        if crypto and not usable:
            notes.insert(0, "Falta USDT: no hay precios actualizados.")
        routes = calculations.build_routes(amount, operation, dollars, usable, broker_fee_pct)
        if not routes:
            raise ToolError("Ninguna fuente de cotizaciones está respondiendo. Probá más tarde.")
        buying = operation == "comprar"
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
        day: Annotated[date, Field(description="Fecha, como AAAA-MM-DD")],
    ) -> HistoricalRate:
        """Cotización de un dólar en una fecha pasada."""
        try:
            with _readable_errors():
                return await data.historical(type, day)
        except ToolError as error:
            if isinstance(error.__cause__, NotFoundError):
                raise ToolError(f"No hay cotización del dólar {type.value} para {day}.") from error
            raise

    @server.tool(annotations=READ_ONLY)
    async def adjust_for_inflation(
        amount: Annotated[Amount, Field(description="Monto en pesos del mes de origen")],
        from_month: Month,
        to_month: Annotated[
            Month | None, Field(description="AAAA-MM. Sin esto, el último mes publicado")
        ] = None,
    ) -> InflationAdjustment:
        """Actualiza un monto en pesos por inflación (IPC) de un mes a otro.

        Sirve para saber cuánto debería ser hoy un sueldo, un alquiler o un precio viejo.
        """
        with _readable_errors():
            inflation = await data.inflation()
            if not inflation:
                raise SourceError("No hay datos de inflación disponibles")
            last = max(entry.month for entry in inflation)
            return calculations.adjust_for_inflation(
                amount, from_month, to_month or last, inflation
            )

    return server


def allowed_hosts() -> list[str]:
    """Los nombres con los que se puede llamar al servidor por HTTP."""
    configured = os.environ.get("MCP_ALLOWED_HOSTS", "").split(",")
    vercel = [
        os.environ.get(name, "")
        for name in ("VERCEL_URL", "VERCEL_BRANCH_URL", "VERCEL_PROJECT_PRODUCTION_URL")
    ]
    hosts = [host.strip() for host in [*configured, *vercel] if host.strip()]
    return ["localhost:*", "127.0.0.1:*", *hosts]


def create_app(sources: Sources | None = None) -> Starlette:
    """La versión HTTP. No guarda sesiones, así que puede correr en funciones sin estado."""
    return create_server(sources).streamable_http_app(
        stateless_http=True,
        json_response=True,
        transport_security=TransportSecuritySettings(allowed_hosts=allowed_hosts()),
    )


def main() -> None:
    """La versión local, que usan Claude Desktop y Claude Code."""
    create_server().run()
