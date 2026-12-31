"""Lectura de las APIs públicas, con una caché corta para no consultarlas de más."""

import asyncio
import time
from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Any

import httpx
from pydantic import BaseModel, TypeAdapter, ValidationError

from dolar_ar_mcp.models import (
    CryptoRate,
    DollarRate,
    DollarType,
    HistoricalRate,
    MonthlyInflation,
    Stablecoin,
)

DOLAR_API = "https://dolarapi.com/v1/dolares"
CRIPTO_YA = "https://criptoya.com/api"
ARGENTINA_DATOS = "https://api.argentinadatos.com/v1"

RATES_TTL = 60.0
INFLATION_TTL = 3600.0

# Cómo llaman las fuentes a cada dólar.
CASAS = {
    DollarType.OFICIAL: "oficial",
    DollarType.MEP: "bolsa",
    DollarType.CCL: "contadoconliqui",
    DollarType.BLUE: "blue",
    DollarType.MAYORISTA: "mayorista",
    DollarType.TARJETA: "tarjeta",
    DollarType.CRIPTO: "cripto",
}
TYPES = {casa: dollar_type for dollar_type, casa in CASAS.items()}


class SourceError(Exception):
    """Una fuente no respondió o respondió algo inesperado."""


class NotFoundError(SourceError):
    """La fuente no tiene el dato pedido."""


class _Dolar(BaseModel):
    casa: str
    compra: float
    venta: float
    fechaActualizacion: datetime


class _Exchange(BaseModel):
    totalAsk: float
    totalBid: float
    time: int


class _Historical(BaseModel):
    compra: float
    venta: float
    fecha: date


class _Inflation(BaseModel):
    fecha: date
    valor: float


class Sources:
    def __init__(
        self,
        transport: httpx.AsyncBaseTransport | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._transport = transport
        self._clock = clock
        self._cache: dict[str, tuple[float, Any]] = {}

    async def dollars(self) -> list[DollarRate]:
        rows = await self._get(DOLAR_API, TypeAdapter(list[_Dolar]), RATES_TTL)
        return [
            DollarRate(
                type=TYPES[row.casa],
                buy=row.compra,
                sell=row.venta,
                updated_at=row.fechaActualizacion,
            )
            for row in rows
            # Un precio en cero es un dato que falta, no una cotización.
            if row.casa in TYPES and row.compra > 0 and row.venta > 0
        ]

    async def crypto(self, coin: Stablecoin) -> list[CryptoRate]:
        url = f"{CRIPTO_YA}/{coin.lower()}/ars/1"
        rows = await self._get(url, TypeAdapter(dict[str, _Exchange]), RATES_TTL)
        return [
            CryptoRate(
                exchange=name,
                p2p=name.endswith("p2p"),
                buy=row.totalBid,
                sell=row.totalAsk,
                updated_at=datetime.fromtimestamp(row.time, UTC),
            )
            for name, row in rows.items()
        ]

    async def historical(self, dollar_type: DollarType, day: date) -> HistoricalRate:
        url = f"{ARGENTINA_DATOS}/cotizaciones/dolares/{CASAS[dollar_type]}/{day:%Y/%m/%d}"
        row = await self._get(url, TypeAdapter(_Historical), RATES_TTL)
        return HistoricalRate(type=dollar_type, date=row.fecha, buy=row.compra, sell=row.venta)

    async def inflation(self) -> list[MonthlyInflation]:
        url = f"{ARGENTINA_DATOS}/finanzas/indices/inflacion"
        rows = await self._get(url, TypeAdapter(list[_Inflation]), INFLATION_TTL)
        return [MonthlyInflation(month=f"{row.fecha:%Y-%m}", pct=row.valor) for row in rows]

    async def _get[T](self, url: str, adapter: TypeAdapter[T], ttl: float) -> T:
        cached = self._cache.get(url)
        if cached and self._clock() - cached[0] < ttl:
            value: T = cached[1]
            return value
        response = await self._request(url)
        try:
            value = adapter.validate_json(response.content)
        except ValidationError as error:
            raise SourceError(f"{response.url.host} respondió con un formato inesperado") from error
        now = self._clock()
        # Las fechas históricas generan muchas URL: lo vencido se descarta para que no crezca.
        self._cache = {k: v for k, v in self._cache.items() if now - v[0] < INFLATION_TTL}
        self._cache[url] = (now, value)
        return value

    async def _request(self, url: str) -> httpx.Response:
        host = httpx.URL(url).host
        async with httpx.AsyncClient(
            transport=self._transport, timeout=10, headers={"User-Agent": "dolar-ar-mcp"}
        ) as client:
            for attempt in range(2):
                try:
                    response = await client.get(url)
                    if response.status_code == 404:
                        raise NotFoundError(f"{host} no tiene ese dato")
                    response.raise_for_status()
                    return response
                except httpx.HTTPError as error:
                    if attempt == 1:
                        raise SourceError(f"{host} no está respondiendo") from error
                    await asyncio.sleep(0.3)
        raise AssertionError("inalcanzable")
