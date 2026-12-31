"""Cuentas puras: no leen la red ni el reloj."""

from datetime import datetime, timedelta
from math import prod

from dolar_ar_mcp.models import (
    CryptoRate,
    DollarRate,
    DollarType,
    InflationAdjustment,
    MonthlyInflation,
    Operation,
    Route,
)

MAX_CRYPTO_AGE = timedelta(hours=1)

RECEIVES = {
    DollarType.OFICIAL: "dólares en tu cuenta bancaria",
    DollarType.MEP: "dólares en tu cuenta del país, a través de un bróker",
    DollarType.CCL: "dólares en una cuenta del exterior, a través de un bróker",
}


def usable_crypto(rates: list[CryptoRate], now: datetime, *, include_p2p: bool) -> list[CryptoRate]:
    """Saca los precios vacíos y los viejos, que suelen parecer los más convenientes."""
    return [
        rate
        for rate in rates
        if rate.buy > 0
        and rate.sell > 0
        and now - rate.updated_at <= MAX_CRYPTO_AGE
        and (include_p2p or not rate.p2p)
    ]


def build_routes(
    amount: float,
    operation: Operation,
    dollars: list[DollarRate],
    crypto: list[CryptoRate],
    broker_fee_pct: float,
    max_exchanges: int = 5,
) -> list[Route]:
    """Compara cuánto se recibe por cada ruta. `crypto` ya tiene que venir filtrado."""
    buying = operation == "comprar"
    fee = broker_fee_pct / 100
    options: list[tuple[str, float, str, datetime]] = []

    for dollar in dollars:
        if dollar.type not in RECEIVES:
            continue
        rate = dollar.sell if buying else dollar.buy
        if dollar.type is not DollarType.OFICIAL:
            rate = rate / (1 - fee) if buying else rate * (1 - fee)
        receives = RECEIVES[dollar.type] if buying else "pesos en tu cuenta"
        options.append((dollar.type.value, rate, receives, dollar.updated_at))

    best_crypto = sorted(crypto, key=lambda r: r.sell if buying else -r.buy)[:max_exchanges]
    for exchange in best_crypto:
        rate = exchange.sell if buying else exchange.buy
        receives = f"USDT en {exchange.exchange}, no dólares" if buying else "pesos en la app"
        options.append((f"usdt:{exchange.exchange}", rate, receives, exchange.updated_at))

    def result(rate: float) -> float:
        return amount / rate if buying else amount * rate

    options.sort(key=lambda option: result(option[1]), reverse=True)
    best = result(options[0][1]) if options else 0
    return [
        Route(
            route=name,
            rate=round(rate, 2),
            result=round(result(rate), 2),
            gap_vs_best_pct=round((1 - result(rate) / best) * 100, 2),
            receives=receives,
            updated_at=updated_at,
        )
        for name, rate, receives, updated_at in options
    ]


def adjust_for_inflation(
    amount: float, from_month: str, to_month: str, inflation: list[MonthlyInflation]
) -> InflationAdjustment:
    """Lleva un monto de un mes a otro. La inflación del mes de origen no se cuenta."""
    if from_month >= to_month:
        raise ValueError("El mes de origen tiene que ser anterior al de destino.")
    available = {entry.month for entry in inflation}
    first, last = min(available), max(available)
    if from_month < first or to_month > last:
        raise ValueError(f"Hay datos de inflación desde {first} hasta {last}.")
    months = [entry for entry in inflation if from_month < entry.month <= to_month]
    start, end = (int(month[:4]) * 12 + int(month[5:]) for month in (from_month, to_month))
    if len(months) != end - start:
        raise ValueError("A la fuente le faltan meses de inflación en ese período.")
    factor = prod(1 + entry.pct / 100 for entry in months)
    return InflationAdjustment(
        amount=amount,
        from_month=from_month,
        to_month=to_month,
        adjusted_amount=round(amount * factor, 2),
        accumulated_pct=round((factor - 1) * 100, 2),
        months=months,
    )
