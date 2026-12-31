"""Datos que devuelven las tools."""

from datetime import date, datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field


class DollarType(StrEnum):
    OFICIAL = "oficial"
    MEP = "mep"
    CCL = "ccl"
    BLUE = "blue"
    MAYORISTA = "mayorista"
    TARJETA = "tarjeta"
    CRIPTO = "cripto"


Stablecoin = Literal["USDT", "USDC"]
Operation = Literal["comprar", "vender"]


class DollarRate(BaseModel):
    type: DollarType
    buy: float = Field(description="Pesos que te pagan por cada dólar que vendés")
    sell: float = Field(description="Pesos que te cuesta cada dólar que comprás")
    updated_at: datetime


class CryptoRate(BaseModel):
    exchange: str
    p2p: bool = Field(description="Si se opera con otra persona y no con la plataforma")
    buy: float = Field(description="Pesos que te pagan por unidad, con comisión incluida")
    sell: float = Field(description="Pesos que te cuesta cada unidad, con comisión incluida")
    updated_at: datetime


class Route(BaseModel):
    route: str
    rate: float = Field(description="Pesos por dólar, con comisión incluida")
    result: float = Field(description="Lo que recibís, en la moneda de `result_currency`")
    gap_vs_best_pct: float = Field(description="Cuánto menos recibís que con la mejor ruta, en %")
    receives: str = Field(description="Qué recibís y dónde queda")
    updated_at: datetime


class RouteComparison(BaseModel):
    operation: Operation
    amount: float
    amount_currency: Literal["ARS", "USD"]
    result_currency: Literal["ARS", "USD"]
    routes: list[Route] = Field(description="De la que más rinde a la que menos")
    notes: list[str]


class HistoricalRate(BaseModel):
    type: DollarType
    date: date
    buy: float
    sell: float


class MonthlyInflation(BaseModel):
    month: str = Field(description="AAAA-MM")
    pct: float


class InflationAdjustment(BaseModel):
    amount: float
    from_month: str
    to_month: str
    adjusted_amount: float
    accumulated_pct: float
    months: list[MonthlyInflation]
