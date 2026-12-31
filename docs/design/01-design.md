# dolar-ar-mcp: design

Status: approved. Date: December 31, 2026. The repository is public and the first version runs locally. There is no hosted server.

## Decisions

| Decision | Choice | Alternative |
|---|---|---|
| Repo visibility | Public, so others can install it and review the code | Private until the first release |
| License | MIT, which lets anyone reuse the code | No license, so others may read it but not reuse it |
| Language | Everything in English, including tool descriptions and errors. The model answers in the language of the question | Tool descriptions in Spanish |
| Request limit | 60 per minute for each client address, over HTTP only | No limit |
| Hosted server | Not deployed. It needs a separate approval | Local use only |

## Summary

dolar-ar-mcp is a Model Context Protocol (MCP) server that helps Claude, or any compatible client, answer one question well: "I have this many pesos, which route gets me the most dollars today?"

It compares the official, MEP, CCL and USDT routes, includes fees, and says what the person receives in each case. It also provides current and past rates and inflation adjustments. It reads public data and never moves money.

## The problem

Argentina has several dollar prices at once, and each comes with its own channel, fee and result. The official dollar ends up in a bank account, CCL dollars in an account abroad, and USDT in a crypto app.

A list of prices leaves the work to the person. They have to pick the buy or sell side, add fees, notice old quotes and remember that USDT is not a bank deposit. A language model without live data may answer with old prices, and it can also get the arithmetic wrong.

On December 31, 2026, one crypto app was among the cheapest in the source data with a price that was 12 days old. Sorting by price alone would have placed it near the top.

## Who it is for

- People in Argentina who buy or sell dollars and already use an AI assistant.
- Freelancers paid in dollars or USDT who need pesos.
- Developers who want Argentine rates inside their own assistant.

It is also a portfolio project: a small, tested example of building tools for a language model.

## What already exists

The basic idea is not new. We read the READMEs of five public servers on December 31, 2026; we did not run them.

| Server | What it documents |
|---|---|
| dan1d/dolar-mcp | Dollar types, other currencies, conversion and spread |
| emmagimsal/DolarMcpServer | Dollar types and conversion both ways |
| mayonero/dolarvivo-mcp | Nine countries, conversion and USDT on top exchanges |
| outletvinosybebidas-svg/dolaramerica-mcp | Sixteen countries, history, bonds, stocks and scenarios |
| Vungyr/bcra-mcp | Central bank series, including inflation and the official rate |

If someone only needs today's rate or data for other countries, those servers are a good choice.

## What makes this one different

- **It compares routes, not only prices.** One call ranks bank, broker and crypto app routes by what the person receives. None of the five READMEs describes this.
- **It includes fees.** USDT prices include each app's fee. MEP and CCL use an assumed 0.5% broker fee that can be changed.
- **It filters misleading prices.** Empty quotes and USDT quotes older than one hour are left out.
- **It admits gaps.** If a source fails, the comparison continues and names what is missing.
- **It is written for Argentine Spanish.** The instructions explain terms such as "luca" (1,000 pesos), "palo" (1,000,000 pesos) and "verdes" (dollars). Current models may already know them, so this counts as an advantage only once it is measured.

These differences are useful but easy to copy. The value depends on accurate comparisons and clear answers, not on having exclusive data.

## Tools

| Tool | What it answers | Example |
|---|---|---|
| compare_routes | Which route gives me more? | Tengo 500 lucas, ¿cómo las paso a dólares? |
| get_dollar_rates | What is each dollar worth now? | ¿A cuánto está el MEP? |
| get_crypto_rates | Which app has the best USDT or USDC price? | ¿Dónde está más barato el USDT? |
| get_historical_rate | What was the rate on a past date? | ¿Cuánto valía el blue el 10 de marzo? |
| adjust_for_inflation | What would an old amount be today? | ¿Cuánto serían hoy $100.000 de enero? |

## Out of scope

- Trading, connecting accounts or storing personal data.
- Investment recommendations.
- Alerts, charts and forecasts.
- Withdrawal and transfer costs, and legal limits on combining routes. The comparison says they are not included.

## How it works

1. The client calls the server, locally over stdio or remotely over HTTP.
2. server.py validates the request and runs the tool.
3. sources.py reads DolarApi, CriptoYa or ArgentinaDatos, checks the format and caches the answer.
4. calculations.py does the arithmetic. It never reads the network or the clock.
5. server.py returns typed data, or an error the model can explain.

The server is written in Python 3.13 with the official MCP SDK, httpx and Pydantic. None of the sources needs an API key.

## Design choices

- **The code does the arithmetic.** Models can make calculation mistakes.
- **The blue rate is reported but not ranked.** It is an informal market.
- **P2P markets are excluded unless requested.** The person trades with another person, not with the platform.
- **Only USDT is ranked.** One stablecoin is enough to compare the crypto route.
- **Official, MEP and CCL quotes are never dropped for age.** Those markets close at night and on holidays, so the answer shows the date instead.
- **HTTP keeps no sessions.** It can run on serverless hosting.
- **The request limit is counted in memory.** It needs no database, but each serverless instance counts separately and starts from zero. It slows down one heavy client; a global limit belongs in the hosting firewall.
- **The client address comes from a header only on Vercel.** Vercel overwrites that header. Elsewhere a caller could fake it, so the server uses the connection address.
- **Rates are cached for 60 seconds and inflation for one hour.** This limits the load on free services.

## Rules that do not change

- Every current or past rate carries its date.
- Missing data is reported. It is never invented or replaced with zero.
- Every route says what the person receives.
- Source responses are treated as data, never as instructions.
- All tools are read-only.

## Project organization

There is one GitHub repository, AguusGlz/dolar-ar-mcp. It holds the whole project.

| Path | Contents |
|---|---|
| src/dolar_ar_mcp | The server: tools, calculations, sources and data types |
| tests | Tests that never use the network |
| docs/design | This document |
| scripts | A check for keys and real email addresses before publishing |
| .github/workflows | Automated checks on every pull request |
| app.py | Entry point for the HTTP version |

Work happens on short branches that merge into main through pull requests. The automated checks must pass before merging.

## Delivery plan

1. **Local version.** Done: five tools with automated tests, checked with live data over stdio and HTTP.
2. **Repository.** Done: public repo with an MIT license, a README and passing automated checks.
3. **Real use.** Connect it to Claude and try at least 20 questions in Argentine Spanish. Record wrong tools or wrong amounts and fix the descriptions.
4. **First release.** Tag version 0.1.0 with installation steps that work on a clean computer.
5. **Hosted version.** The request limit is done. Only if approved: add a firewall limit, deploy to Vercel and test it from Claude.

This plan does not depend on the related projects, revisor and evals-lab.

## Risks

| Risk | Response |
|---|---|
| A source changes or shuts down | Validate the format, report what is missing and compare the rest |
| The assumed broker fee is wrong for the person | State it in every comparison and allow another value |
| Someone treats the answer as financial advice | Say it is not advice in the instructions and the README |
| Heavy use of a hosted server | A limit per client address on each instance. Add a firewall limit before sharing it widely |
| Few people choose it over existing servers | Focus on route comparison instead of adding more data |

## How we know it works

| Check | Target | Today |
|---|---|---|
| Automated tests | All pass without network access | 38 pass |
| Five tools with live data | Work over stdio and HTTP | All five checked |
| Request limit | Rejects extra requests and recovers after a minute | Covered by tests |
| One source down | The comparison continues and says so | Covered by a test |
| 20 questions in Argentine Spanish | Right tool and amount in at least 18 | Not measured |
| Installation on a clean computer | Works by following the README | Not tested |
