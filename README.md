# dolar-ar-mcp

An [MCP](https://modelcontextprotocol.io) server that helps Claude, or any compatible client, compare the ways to buy and sell dollars in Argentina.

> "Tengo 500 lucas, ¿por dónde me conviene pasarlas a dólares?"

It ranks the official, MEP, CCL and USDT routes by what you receive, with fees included. It reads public data, needs no API keys and never moves money.

You can ask in Argentine Spanish or English: the server explains terms such as "luca", "palo" and "verdes" to the model. The reasoning behind the project is in the [design document](docs/design/01-design.md).

## Tools

| Tool | What it does |
|---|---|
| `compare_routes` | Ranks routes for buying or selling dollars |
| `get_dollar_rates` | Current official, MEP, CCL, blue, wholesale, card and crypto rates |
| `get_crypto_rates` | USDT or USDC price on each app |
| `get_historical_rate` | Rate on a past date |
| `adjust_for_inflation` | Updates an amount in pesos from one month to another |

## Install

You need [Git](https://git-scm.com/) and [uv](https://docs.astral.sh/uv/), which also installs Python.

```bash
git clone https://github.com/AguusGlz/dolar-ar-mcp.git
cd dolar-ar-mcp
uv sync
```

In the examples below, replace `/path/to/dolar-ar-mcp` with the folder you cloned.

**Claude Code**

```bash
claude mcp add dolar-ar -- uv run --directory /path/to/dolar-ar-mcp dolar-ar-mcp
```

**Claude Desktop**, in `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "dolar-ar": {
      "command": "uv",
      "args": ["run", "--directory", "/path/to/dolar-ar-mcp", "dolar-ar-mcp"]
    }
  }
}
```

**HTTP**, at `http://localhost:8000/mcp`:

```bash
uv run uvicorn app:app
```

To serve it from another domain, add the host to `MCP_ALLOWED_HOSTS`, separated by commas. Vercel hosts are detected automatically.

Each client address can make 60 requests per minute. After that, the server answers `429` and says how long to wait. Change the number with `MCP_RATE_LIMIT_PER_MINUTE`.

The count lives in the memory of each process, so on serverless hosting every instance counts separately and starts from zero. This slows down a single heavy client, but it is not a global limit or protection against an attack. For that, also set a limit in your host's firewall. Behind a proxy other than Vercel, all clients may share one address and one limit.

## How it compares

- **Fees:** USDT prices include each app's fee. MEP and CCL assume a 0.5% broker fee, which you can change.
- **Misleading prices:** empty quotes and USDT quotes older than one hour are left out.
- **P2P markets:** excluded unless you ask for them.
- **Blue rate:** reported but not ranked, because it is an informal market.
- **Source failures:** the comparison continues with the rest and says what is missing.

Withdrawal and transfer costs are not included, and the server does not check legal limits on combining routes.

## Development

```bash
uv run pytest            # does not use the network
uv run ruff check
uv run ruff format --check
uv run mypy src app.py
bash scripts/check_public.sh
```

## Data sources

- [DolarApi](https://dolarapi.com): dollar rates.
- [CriptoYa](https://criptoya.com): crypto prices by app.
- [ArgentinaDatos](https://argentinadatos.com): past rates and inflation.

This is an independent project, not affiliated with those sources. The information is for reference only and **is not financial advice**.

## License

[MIT](LICENSE)
