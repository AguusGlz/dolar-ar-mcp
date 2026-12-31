import pytest
from mcp import Client

DOLAR = "dolarapi.com"
CRIPTO = "criptoya.com"


async def test_lists_read_only_tools(server):
    async with Client(server) as client:
        tools = (await client.list_tools()).tools
    assert {tool.name for tool in tools} == {
        "get_dollar_rates",
        "get_crypto_rates",
        "compare_routes",
        "get_historical_rate",
        "adjust_for_inflation",
    }
    assert all(tool.annotations.read_only_hint and tool.description for tool in tools)


async def test_filters_dollar_types(call):
    rates = await call("get_dollar_rates", types=["mep"])
    assert [(rate["type"], rate["buy"], rate["sell"]) for rate in rates] == [("mep", 1090, 1100)]


async def test_ignores_unknown_dollars(call):
    assert len(await call("get_dollar_rates")) == 4


async def test_crypto_skips_empty_old_and_p2p(call):
    assert [rate["exchange"] for rate in await call("get_crypto_rates")] == ["cheap", "expensive"]


async def test_crypto_can_include_p2p(call):
    rates = await call("get_crypto_rates", include_p2p=True)
    assert [rate["exchange"] for rate in rates] == ["binancep2p", "cheap", "expensive"]


async def test_buying_ranks_the_cheapest_first(call):
    result = await call("compare_routes", amount=500_000, broker_fee_pct=0)
    routes = result["routes"]
    assert [r["route"] for r in routes] == ["oficial", "mep", "ccl", "usdt:cheap", "usdt:expensive"]
    assert routes[0]["result"] == 500
    assert routes[0]["gap_vs_best_pct"] == 0
    assert routes[3]["result"] == 400
    assert routes[3]["gap_vs_best_pct"] == 20
    assert result["result_currency"] == "USD"


async def test_selling_ranks_the_highest_payer_first(call):
    result = await call("compare_routes", amount=100, operation="sell", broker_fee_pct=0)
    routes = result["routes"]
    assert [r["route"] for r in routes] == ["usdt:expensive", "usdt:cheap", "ccl", "mep", "oficial"]
    assert routes[0]["result"] == 121_000
    assert result["result_currency"] == "ARS"


@pytest.mark.parametrize(("operation", "expected"), [("buy", 990), ("sell", 1_079_100_000)])
async def test_broker_fee_always_costs(call, operation, expected):
    amount = 1_100_000 if operation == "buy" else 1_000_000
    result = await call("compare_routes", amount=amount, operation=operation, broker_fee_pct=1)
    mep = next(route for route in result["routes"] if route["route"] == "mep")
    assert mep["result"] == pytest.approx(expected)


async def test_comparison_survives_one_source_down(call, apis):
    apis.down = {CRIPTO}
    result = await call("compare_routes", amount=1000)
    assert [route["route"] for route in result["routes"]] == ["oficial", "mep", "ccl"]
    assert "USDT is missing" in result["notes"][0]


async def test_comparison_fails_with_every_source_down(fail, apis):
    apis.down = {CRIPTO, DOLAR}
    assert "No rate source" in await fail("compare_routes", amount=1000)


@pytest.mark.parametrize("amount", [0, -5])
async def test_rejects_invalid_amounts(fail, amount):
    assert "amount" in await fail("compare_routes", amount=amount)


async def test_historical_rate(call):
    rate = await call("get_historical_rate", type="mep", day="2026-12-01")
    assert (rate["date"], rate["sell"]) == ("2026-12-01", 1085)


async def test_historical_rate_without_data(fail):
    message = await fail("get_historical_rate", type="mep", day="2030-01-01")
    assert "There is no mep dollar rate for 2030-01-01" in message


async def test_inflation_skips_the_starting_month(call):
    result = await call(
        "adjust_for_inflation", amount=1000, from_month="2026-08", to_month="2026-10"
    )
    assert result["adjusted_amount"] == 1320
    assert result["accumulated_pct"] == 32
    assert [month["month"] for month in result["months"]] == ["2026-09", "2026-10"]


async def test_inflation_defaults_to_the_last_month(call):
    result = await call("adjust_for_inflation", amount=1000, from_month="2026-10")
    assert (result["to_month"], result["adjusted_amount"]) == ("2026-11", 1050)


@pytest.mark.parametrize(
    ("months", "message"),
    [
        ({"from_month": "2026-10", "to_month": "2026-12"}, "to 2026-11"),
        ({"from_month": "2020-01"}, "from 2026-08"),
        ({"from_month": "2026-10", "to_month": "2026-09"}, "earlier"),
        ({"from_month": "2026-13"}, "from_month"),
    ],
)
async def test_inflation_explains_invalid_months(fail, months, message):
    assert message in await fail("adjust_for_inflation", amount=1000, **months)


async def test_source_down_is_explained(fail, apis):
    apis.down = {DOLAR}
    assert "dolarapi.com is not responding" in await fail("get_dollar_rates")


async def test_unexpected_format_is_explained(fail, apis):
    apis.responses["/v1/dolares"] = {"error": "maintenance"}
    assert "unexpected format" in await fail("get_dollar_rates")


async def test_zero_prices_count_as_missing(call, fail, apis):
    apis.responses["/v1/dolares"][1]["venta"] = 0
    result = await call("compare_routes", amount=1000)
    assert "mep" not in [route["route"] for route in result["routes"]]
    assert "No current rate for: mep" in result["notes"][0]
    assert "mep" in await fail("get_dollar_rates", types=["mep"])


async def test_comparison_warns_when_every_crypto_price_is_old(call, apis):
    prices = apis.responses["/api/usdt/ars/1"]
    apis.responses["/api/usdt/ars/1"] = {"old": prices["old"]}
    result = await call("compare_routes", amount=1000)
    assert "USDT is missing" in result["notes"][0]


async def test_inflation_rejects_gaps(fail, apis):
    del apis.responses["/v1/finanzas/indices/inflacion"][2]
    assert "missing inflation months" in await fail(
        "adjust_for_inflation", amount=1000, from_month="2026-08"
    )
