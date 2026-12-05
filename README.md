# squidlor — Python client for the Squidlor REST API

A typed Python client for the [Squidlor](https://squidlor.com) Aggregator
REST API: the on-chain oracle state of the Squidlor price feeds, exposed as
JSON over HTTPS.

Squidlor is a price-oracle network. Every price this client returns from the
feeds endpoints is derived from a live read of an on-chain `Aggregator`
contract — the same value a smart contract would have read at that moment —
plus the recorded history, per-source audit trail and provider scorecards
that the chain itself does not store.

- **Docs:** https://docs.squidlor.com/api
- **Machine-readable spec (OpenAPI 3.1):** https://api.squidlor.com/aggregator/openapi.json
- **License:** MIT

> **Never use this API as the price input to on-chain logic.** It is an
> HTTP endpoint: responses are cached for ~10 seconds and can be
> intercepted, none of which is true of an `eth_call`. For contracts, read
> the aggregator directly. This client is for dashboards, bots, analytics
> and agents.

## Installation

```bash
pip install squidlor
```

Requires Python 3.9+. The only runtime dependency is
[`httpx`](https://www.python-httpx.org/).

## Quick start

No API key is needed to start — the data is public on-chain state.

```python
from squidlor import SquidlorClient

with SquidlorClient() as client:
    # Just the number: the on-chain median for a pair.
    value = client.get_value("BTC/USD")
    print(value.value, value.healthy_count, value.updated_at)
    # Decimal('41652.6')  1  1796474967

    # Every feed on the chain (Arc by default), with live medians.
    for feed in client.list_feeds().feeds:
        print(feed.pair, feed.median, feed.healthy_count, "/", feed.total_sources)

    # Full state of one feed, including every source behind the median.
    feed = client.get_feed("BTC/USD")
    for source in feed.sources:
        print(source.name, source.price, "stale:", source.is_stale)
```

Pairs are written `BTC/USD` (the client converts them to the `BTC_USD`
path form for you) and are case-insensitive. Prices the API returns as
decimal strings are exposed as `decimal.Decimal` — no float precision loss.

### With an API key

A key raises your rate limits and unlocks per-project usage stats. Get one
(free) at [build.squidlor.com](https://build.squidlor.com).

```python
client = SquidlorClient(api_key="sq_live_...")
```

| Tier        | Requests/minute | History lookback |
|-------------|-----------------|------------------|
| No key      | 30 (per IP)     | 30 days          |
| Free key    | 300             | 30 days          |
| Pro         | 3,000           | unlimited        |

After every call, `client.last_response` holds the rate-limit headers of
the most recent response (`rate_limit`, `rate_remaining`, `tier`,
`history_clamped`, …), so you can see which tier you were billed against
and whether a history window was clamped to your plan's lookback.

### Async

Every method also exists on `AsyncSquidlorClient` with the same signature:

```python
import asyncio
from squidlor import AsyncSquidlorClient

async def main():
    async with AsyncSquidlorClient() as client:
        value = await client.get_value("ETH/USD")
        print(value.value)

asyncio.run(main())
```

## What you can read

### Feeds — on-chain aggregator state

```python
client.list_feeds()                       # every feed on a chain
client.list_feeds(5042)                   # chain by slug or numeric id
client.get_feed("BTC/USD")                # full state, incl. every source
client.get_value("BTC/USD")               # just the number
client.get_constituents("NVDA/USD")       # live quotes behind the equity leg
```

`get_constituents` is for USD equity pairs only. It returns both the stored
on-chain leg and a live recomputation (`live_off_chain_median`) — what
Squidlor *would* publish right now. The live figure is **not** the on-chain
number and must never be substituted for it; the API repeats this in the
`warning` field of every response, and the model carries it through.

A feed whose aggregate cannot currently be read (too few healthy sources)
still appears in `list_feeds`, with `peek_error` set and `median` absent;
`get_value` raises `ServiceUnavailableError` instead. Always check the
status first — never treat a missing value as zero.

### History, candles and the audit trail

These are served from the recorded rounds, so they need a deployment with
history enabled (the production one has it). On the anonymous and free
tiers the window is clamped to 30 days — not rejected: you get the data
plus `X-History-Clamped: true`, visible as
`client.last_response.history_clamped`.

```python
history = client.get_history("BTC/USD", interval="1h", limit=100)
for point in history.points:              # oldest-first
    print(point.ts, point.median)

candles = client.get_ohlc("BTC/USD", interval="1h")
for candle in candles.candles:
    print(candle.t, candle.open, candle.high, candle.low, candle.close)

# The audit trail: every source's price at each sampled round, its
# deviation from the median in basis points, and its staleness flag.
audit = client.get_audit("BTC/USD", flagged=True)   # only anomalous rounds
for round_ in audit.rounds:                          # newest-first
    print(round_.ts, round_.median, round_.flag_reasons)
```

`from_` / `to` accept unix seconds, unix milliseconds, ISO-8601 strings or
`datetime` objects.

### Point-in-time reads and proofs

```python
at = client.get_price_at("BTC/USD", at=1785973410, tolerance=300)
print(at.offset_seconds)                  # how far the observation sits
print(at.observation.median)              # ...and what every source said

proof = client.get_price_proof("BTC/USD", at=1785973410)
print(proof.root, proof.leaf, proof.proof)  # verify inclusion yourself
```

Recording is sampled, so an exact-timestamp answer does not exist and the
endpoint never pretends it does: you get the nearest observation with its
distance attached. Outside `tolerance` the API answers 404
`NO_OBSERVATION`. Proofs are anchored per closed period; an observation in
the still-open period is not provable yet, and the endpoint says so rather
than returning an unproven answer.

### Provider scorecards

```python
cards = client.list_providers()                       # default: last 7 days
for card in cards.providers:
    print(card.name, card.fresh_rate, card.deviation)

card = client.get_provider("pyth", pair="BTC/USD")    # one source
```

`fresh_rate` is the share of sampled rounds in which the source was inside
its staleness window — the closest thing here to uptime. Deviation is
measured against the round median, not against truth.

### Realtime prices (off-chain, 1 second)

A median across live venue WebSockets, republished every second. **This is
not the value a contract reads** — use the feeds endpoints for anything
that must agree with on-chain state, and this feed for charts, tickers and
alerts. Every tick carries `age_ms`/`stale` (on list/single reads) so you
never have to guess how current a number is.

```python
prices = client.list_prices(["BTC", "ETH"])
tick = client.get_price("BTC")
print(tick.price, tick.venues)            # the venue readings behind it

# Server-Sent Events: a snapshot frame, then one tick per symbol/second.
for message in client.stream_prices(symbols=["BTC"]):
    if message.event == "tick":
        print(message.data.symbol, message.data.price)
```

At most 5 concurrent streams per caller — filter with `symbols` rather
than opening several connections.

### Daily price book

One price per asset per 00:00 UTC boundary, kept permanently. The
settlement shape: exact day in, one price out — it never substitutes a
neighbouring day.

```python
coverage = client.daily_coverage()        # check for gaps before charting
board = client.daily_board(day="2026-08-27", asset_class="crypto")
series = client.daily_series("BTC", from_="2026-01-01")
snapshot = client.daily_price("NVDA", "2026-08-27")
print(snapshot.price.price, snapshot.price.source)
```

Read a row's `source` before trusting it for settlement: `price-stream`
and `equity-median` rows are live captures, `onchain:` rows come from the
aggregator, `backfill:` rows are external daily candles seeded for days
that predate the service.

### Randomness and events

```python
rand = client.get_randomness()            # 404 on chains without a contract
for req in rand.recent_requests:
    print(req.sequence_number, req.fulfilled, req.randomness)

events = client.list_events()
event = client.get_event(events.events[0].event_id)
print(event.question, event.aggregated.outcome)
```

### Legacy routes

The deprecated query-param routes (`/v1/feeds?chainId=`, `/v1/randomness`,
`/v1/events`) are covered by `list_feeds_legacy`, `get_feed_legacy`,
`get_value_legacy`, `get_randomness_legacy`, `list_events_legacy` and
`get_event_legacy`. New integrations should use the chain-scoped methods:
unlike the legacy guard, the scoped routes return 404 for an unknown chain
instead of silently serving another chain's prices.

## Errors

Every HTTP failure raises `SquidlorApiError` (mirroring the official
TypeScript SDK), carrying `status`, `code` and `retry_after_sec`:

```python
from squidlor import SquidlorClient, SquidlorApiError, RateLimitError

client = SquidlorClient()
try:
    client.get_value("BTC/USD")
except RateLimitError as err:
    print("slow down for", err.retry_after_sec, "seconds")
except SquidlorApiError as err:
    print(err.status, err.code, err.message)
```

Subclasses: `AuthenticationError` (401), `NotFoundError` (404),
`RateLimitError` (429), `ServiceUnavailableError` (503). Connection-level
failures raise `SquidlorTransportError`. Many route-guard errors carry only
a human-readable `message` and no `code` — switch on `status`, not on the
message text.

The client retries 429/5xx responses and transport errors with exponential
backoff (honouring `Retry-After`); tune with `max_retries` and
`backoff_factor`, or disable with `max_retries=0`.

**Poll politely.** Responses are cached server-side for 10 seconds and
feeds only change when an update lands on-chain. Polling every second gets
you the same bytes ten times and burns your quota; once every 10–30
seconds is plenty for a live dashboard. Use `updated_at` to detect real
change.

## Development

```bash
git clone <this repo> && cd squidlor-python-client
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest          # unit tests, HTTP mocked with respx — no network needed
ruff check .
python -m build # sdist + wheel
```

A runnable end-to-end example against the live API lives in
[`examples/quickstart.py`](examples/quickstart.py).

## Notes on coverage

Method names map one-to-one onto the OpenAPI operations served at
`/openapi.json`, plus the three documented endpoints that page describes
but the served spec does not list (`/at`, `/at/proof`, `/providers`). For
`/at`, the requested moment is sent as the `at` query parameter (with
`tolerance` in seconds, as documented); the point-in-time, proof and
scorecard models keep the full response payload in `.raw` so nothing the
API returns is lost while those shapes settle.
