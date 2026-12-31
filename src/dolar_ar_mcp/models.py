"""Data returned by the tools."""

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
Operation = Literal["buy", "sell"]


class DollarRate(BaseModel):
    type: DollarType
    buy: float = Field(description="Pesos you are paid for each dollar you sell")
    sell: float = Field(description="Pesos you pay for each dollar you buy")
    updated_at: datetime


class CryptoRate(BaseModel):
    exchange: str
    p2p: bool = Field(description="Whether you trade with another person instead of the platform")
    buy: float = Field(description="Pesos you are paid per unit, fee included")
    sell: float = Field(description="Pesos you pay per unit, fee included")
    updated_at: datetime


class Route(BaseModel):
    route: str
    rate: float = Field(description="Pesos per dollar, fee included")
    result: float = Field(description="What you receive, in `result_currency`")
    gap_vs_best_pct: float = Field(
        description="How much less you receive than with the best route, in %"
    )
    receives: str = Field(description="What you receive and where it ends up")
    updated_at: datetime


class RouteComparison(BaseModel):
    operation: Operation
    amount: float
    amount_currency: Literal["ARS", "USD"]
    result_currency: Literal["ARS", "USD"]
    routes: list[Route] = Field(description="From the best result to the worst")
    notes: list[str]


class HistoricalRate(BaseModel):
    type: DollarType
    date: date
    buy: float
    sell: float


class MonthlyInflation(BaseModel):
    month: str = Field(description="YYYY-MM")
    pct: float


class InflationAdjustment(BaseModel):
    amount: float
    from_month: str
    to_month: str
    adjusted_amount: float
    accumulated_pct: float
    months: list[MonthlyInflation]
