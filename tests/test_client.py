"""Endpoint coverage tests: every public method, mocked HTTP via respx."""

from datetime import datetime, timezone
from decimal import Decimal

import httpx

from squidlor import SquidlorClient, models

from .conftest import (
    AUDIT,
    CONSTITUENTS,
    DAILY_BOARD,
    DAILY_COVERAGE,
    DAILY_SERIES,
    DAILY_SNAPSHOT,
    EVENT,
    EVENTS_LIST,
    FEED_DETAIL,
    FEED_LIST,
    FEED_VALUE,
    HISTORY,
    LEGACY_VALUE,
    OHLC,
    POINT_IN_TIME,
    PRICE_LIST,
    PRICE_TICK,
    PROOF,
    PROVIDERS,
    RANDOMNESS,
    RATE_HEADERS,
    SERVICE_INFO,
)


def test_service_info(router, client):
    router.get("/").mock(return_value=httpx.Response(200, json=SERVICE_INFO))
    info = client.service_info()
    assert isinstance(info, models.ServiceInfo)
    assert info.name == "squidlor-aggregator-api"
    assert info.chains == ["arc"]
    assert info.endpoints["GET /health"] == "service health"


def test_health(router, client):
    router.get("/health").mock(
        return_value=httpx.Response(
            200, json={"status": "ok", "service": "aggregator-api", "env": "production"}
        )
    )
    health = client.health()
    assert health.status == "ok"
    assert health.env == "production"


def test_metering_health(router, client):
    router.get("/health/metering").mock(
        return_value=httpx.Response(
            200,
            json={
                "status": "ok",
                "configured": {"keyAuth": True},
                "keyCache": {"size": 12},
                "rateLimiter": {"healthy": True},
                "usage": {"pending": 3},
                "mongo": "connected",
            },
        )
    )
    metering = client.metering_health()
    assert metering.mongo == "connected"
    assert metering.key_cache["size"] == 12


def test_list_feeds(router, client):
    route = router.get("/v1/arc/feeds").mock(
        return_value=httpx.Response(200, json=FEED_LIST, headers=RATE_HEADERS)
    )
    result = client.list_feeds()
    assert route.called
    assert result.chain_id == 5042002
    assert result.count == 2
    btc, nvda = result.feeds
    assert btc.median == Decimal("63460.28")
    assert btc.healthy_count == 2
    # A feed whose peek() reverted still appears, with median absent.
    assert nvda.median is None
    assert "NotEnoughHealthySources" in nvda.peek_error
    # Rate-limit headers are surfaced on the client.
    assert client.last_response.rate_limit == 30
    assert client.last_response.tier == "anon"


def test_list_feeds_by_chain_id(router, client):
    route = router.get("/v1/5042/feeds").mock(
        return_value=httpx.Response(200, json=FEED_LIST)
    )
    client.list_feeds(5042)
    assert route.called


def test_get_feed(router, client):
    route = router.get("/v1/arc/feeds/BTC_USD").mock(
        return_value=httpx.Response(200, json=FEED_DETAIL)
    )
    feed = client.get_feed("BTC/USD")
    assert route.called
    assert feed.median == Decimal("63460.28")
    assert feed.median_raw == "6346028000000"
    assert feed.latest_round_id == "4128"
    assert len(feed.sources) == 2
    assert feed.sources[0].price == Decimal("63460.28")
    assert feed.sources[1].error == "read failed"
    assert feed.sources[1].is_stale is True


def test_get_value(router, client):
    router.get("/v1/arc/feeds/BTC_USD/value").mock(
        return_value=httpx.Response(200, json=FEED_VALUE)
    )
    value = client.get_value("BTC/USD")
    assert isinstance(value.value, Decimal)
    assert value.value == Decimal("63460.28")
    assert value.value_raw == "6346028000000"
    assert value.decimals == 8
    assert value.healthy_count == 2
    assert value.updated_at == 1785974400


def test_pair_normalisation(router, client):
    route = router.get("/v1/arc/feeds/BTC_USD/value").mock(
        return_value=httpx.Response(200, json=FEED_VALUE)
    )
    client.get_value("btc/usd")
    assert route.called
    assert "/v1/arc/feeds/BTC_USD/value" in str(route.calls.last.request.url)


def test_get_constituents(router, client):
    router.get("/v1/arc/feeds/NVDA_USD/constituents").mock(
        return_value=httpx.Response(200, json=CONSTITUENTS)
    )
    result = client.get_constituents("NVDA/USD")
    assert result.on_chain_squidlor.price == Decimal("181.44")
    assert result.live_off_chain_median == 181.52
    assert result.contributors == ["yahoo", "nasdaq"]
    assert result.sources[2].error == "no FINNHUB_API_KEY configured"
    assert result.warning  # the standing caveat is carried through


def test_get_history_params_and_parsing(router, client):
    route = router.get("/v1/arc/feeds/BTC_USD/history").mock(
        return_value=httpx.Response(
            200,
            json=HISTORY,
            headers={"X-History-Clamped": "true", "X-History-Lookback-Days": "30"},
        )
    )
    result = client.get_history(
        "BTC/USD",
        from_=datetime(2026, 8, 1, tzinfo=timezone.utc),
        interval="1h",
        limit=100,
    )
    url = route.calls.last.request.url
    assert url.params["interval"] == "1h"
    assert url.params["limit"] == "100"
    assert url.params["from"] == "2026-08-01T00:00:00Z"
    assert result.interval == "1h"
    assert result.points[0].median == Decimal("63390.04")
    assert result.points[0].bucket == "2026-08-04T11:00:00.000Z"
    assert client.last_response.history_clamped is True
    assert client.last_response.history_lookback_days == 30


def test_get_ohlc(router, client):
    router.get("/v1/arc/feeds/BTC_USD/ohlc").mock(
        return_value=httpx.Response(200, json=OHLC)
    )
    result = client.get_ohlc("BTC_USD")
    candle = result.candles[0]
    assert candle.open == 63310.5
    assert candle.close == 63451.9
    assert candle.samples == 60


def test_get_audit_flagged(router, client):
    route = router.get("/v1/arc/feeds/BTC_USD/audit").mock(
        return_value=httpx.Response(200, json=AUDIT)
    )
    result = client.get_audit("BTC/USD", flagged=True, source="pyth")
    url = route.calls.last.request.url
    assert url.params["flagged"] == "true"
    assert url.params["source"] == "pyth"
    round_ = result.rounds[0]
    assert round_.flagged is True
    assert round_.max_abs_deviation_bps == 142.0
    assert round_.sources[1].deviation_bps == 142.0


def test_get_price_at(router, client):
    route = router.get("/v1/arc/feeds/BTC_USD/at").mock(
        return_value=httpx.Response(200, json=POINT_IN_TIME)
    )
    result = client.get_price_at("BTC/USD", at=1785973410, tolerance=300)
    url = route.calls.last.request.url
    assert url.params["at"] == "1785973410"
    assert url.params["tolerance"] == "300"
    assert result.offset_seconds == -30.0
    assert result.observation.median == Decimal("63460.28")
    assert result.observation.sources[1].name == "pyth:BTC/USD"


def test_get_price_proof(router, client):
    router.get("/v1/arc/feeds/BTC_USD/at/proof").mock(
        return_value=httpx.Response(200, json=PROOF)
    )
    proof = client.get_price_proof("BTC/USD", at=1785973410)
    assert proof.root == "0x" + "ab" * 32
    assert proof.leaf == "0x" + "cd" * 32
    assert proof.proof == ["0x" + "ef" * 32]
    assert proof.anchor_tx == "0x" + "12" * 32
    assert proof.observation.observation.median == Decimal("63460.28")


def test_list_providers(router, client):
    router.get("/v1/arc/providers").mock(
        return_value=httpx.Response(200, json=PROVIDERS)
    )
    result = client.list_providers()
    card = result.providers[0]
    assert card.name == "pyth:BTC/USD"
    assert card.kind == "oracle"
    assert card.fresh_rate == 0.995
    assert card.deviation["p95"] == 42.0
    assert result.summary["reliable"] == ["pyth:BTC/USD"]


def test_get_provider(router, client):
    router.get("/v1/arc/providers/pyth").mock(
        return_value=httpx.Response(200, json=PROVIDERS["providers"][0])
    )
    card = client.get_provider("pyth")
    assert card.fresh_rate == 0.995
    assert card.worst["deviationBps"] == 142


def test_get_randomness(router, client):
    route = router.get("/v1/arc/randomness").mock(
        return_value=httpx.Response(200, json=RANDOMNESS)
    )
    result = client.get_randomness(limit=10)
    assert route.calls.last.request.url.params["limit"] == "10"
    assert result.fee_eth == "0.000105"
    assert result.total_requests == "128"
    assert result.recent_requests[0].fulfilled is True
    assert result.recent_requests[0].randomness.startswith("0x")
    assert result.recent_requests[1].fulfilled is False
    assert result.recent_requests[1].randomness is None


def test_list_events(router, client):
    router.get("/v1/arc/events").mock(
        return_value=httpx.Response(200, json=EVENTS_LIST)
    )
    result = client.list_events()
    assert result.mode == "MAJORITY"
    assert result.events[0].aggregated.outcome == "YES"
    assert result.events[0].per_source[0].resolved is True


def test_get_event(router, client):
    router.get(f"/v1/arc/events/{EVENT['eventId']}").mock(
        return_value=httpx.Response(200, json=EVENT)
    )
    event = client.get_event(EVENT["eventId"])
    assert event.question.startswith("Will BTC close above")
    assert event.liveness_seconds == 7200


def test_list_prices(router, client):
    route = router.get("/v1/prices").mock(
        return_value=httpx.Response(200, json=PRICE_LIST)
    )
    result = client.list_prices(["btc", "eth"])
    assert route.calls.last.request.url.params["symbols"] == "BTC,ETH"
    tick = result.prices[0]
    assert tick.price == 64919.98
    assert tick.venues["coinbase"] == 64867.34
    assert tick.stale is False


def test_get_price(router, client):
    router.get("/v1/prices/BTC").mock(return_value=httpx.Response(200, json=PRICE_TICK))
    tick = client.get_price("btc")
    assert tick.symbol == "BTC"
    assert tick.seq == 302


def test_stream_prices(router, client):
    body = (
        "retry: 2000\n"
        "\n"
        "event: snapshot\n"
        'data: {"prices": [{"symbol": "BTC", "price": 64926.08, "priceRaw": '
        '"6492608000000", "decimals": 8, "ts": 1785958032015, "seq": 312, '
        '"venues": {"coinbase": 64875}, "freshestAgeMs": 71, "ageMs": 384, '
        '"stale": false}], "engineAgeMs": 383}\n'
        "\n"
        "event: tick\n"
        'data: {"symbol": "BTC", "price": 64926.08, "priceRaw": "6492608000000", '
        '"decimals": 8, "ts": 1785958032015, "seq": 312, '
        '"venues": {"coinbase": 64875}, "freshestAgeMs": 71}\n'
        "\n"
        "event: event\n"
        'data: {"type": "deviation", "symbol": "BTC", "changeBps": 55}\n'
        "\n"
    )
    router.get("/v1/prices/stream").mock(
        return_value=httpx.Response(
            200, text=body, headers={"Content-Type": "text/event-stream"}
        )
    )
    messages = list(client.stream_prices(symbols="BTC"))
    assert [m.event for m in messages] == ["snapshot", "tick", "event"]
    assert isinstance(messages[0].data, models.PriceList)
    assert messages[0].data.prices[0].price == 64926.08
    assert isinstance(messages[1].data, models.PriceTick)
    assert messages[1].data.seq == 312
    assert messages[2].data == {"type": "deviation", "symbol": "BTC", "changeBps": 55}


def test_daily_coverage(router, client):
    router.get("/v1/daily/coverage").mock(
        return_value=httpx.Response(200, json=DAILY_COVERAGE)
    )
    coverage = client.daily_coverage()
    assert coverage.classes[0].asset_class == "crypto"
    assert coverage.classes[0].rows == 41230
    assert coverage.recent_gaps["missingDays"] == ["2026-08-19"]


def test_daily_board(router, client):
    route = router.get("/v1/daily").mock(
        return_value=httpx.Response(200, json=DAILY_BOARD)
    )
    board = client.daily_board(day="2026-08-27", asset_class="crypto")
    url = route.calls.last.request.url
    assert url.params["day"] == "2026-08-27"
    assert url.params["class"] == "crypto"
    assert board.prices[0].price == 79023.75
    assert board.prices[0].source == "price-stream"
    assert board.prices[0].offset_ms == 812


def test_daily_series(router, client):
    router.get("/v1/daily/BTC").mock(
        return_value=httpx.Response(200, json=DAILY_SERIES)
    )
    series = client.daily_series("BTC", from_="2026-08-01", to="2026-08-27")
    assert series.from_day == "2026-08-01"
    assert series.prices[0].day == "2026-08-27"


def test_daily_price(router, client):
    router.get("/v1/daily/BTC/2026-08-27").mock(
        return_value=httpx.Response(200, json=DAILY_SNAPSHOT)
    )
    snapshot = client.daily_price("BTC", "2026-08-27")
    assert snapshot.price.symbol == "BTC"
    assert snapshot.price.price == 79023.75


def test_legacy_value(router, client):
    router.get("/v1/feeds/BTC_USD/value").mock(
        return_value=httpx.Response(200, json=LEGACY_VALUE)
    )
    value = client.get_value_legacy("BTC/USD", chain_id=5042002)
    assert value.ok is True
    assert value.total_sources == 2
    assert value.mode == "MEDIAN"
    assert value.value == Decimal("63460.28")


def test_api_key_sent_as_bearer(router):
    route = router.get("/health").mock(
        return_value=httpx.Response(200, json={"status": "ok"})
    )
    with SquidlorClient(api_key="sq_live_test", max_retries=0) as keyed:
        keyed.health()
    assert route.calls.last.request.headers["authorization"] == "Bearer sq_live_test"
