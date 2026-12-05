"""Async client smoke tests (run with asyncio.run; no pytest-asyncio needed)."""

import asyncio
from decimal import Decimal

import httpx

from squidlor import AsyncSquidlorClient

from .conftest import FEED_LIST, FEED_VALUE


def test_async_get_value(router):
    router.get("/v1/arc/feeds/BTC_USD/value").mock(
        return_value=httpx.Response(200, json=FEED_VALUE)
    )

    async def main():
        async with AsyncSquidlorClient(max_retries=0) as client:
            return await client.get_value("BTC/USD")

    value = asyncio.run(main())
    assert value.value == Decimal("63460.28")


def test_async_list_feeds_and_stream(router):
    router.get("/v1/arc/feeds").mock(return_value=httpx.Response(200, json=FEED_LIST))
    body = (
        "event: tick\n"
        'data: {"symbol": "ETH", "price": 3500.5, "priceRaw": "350050000000", '
        '"decimals": 8, "ts": 1785958032015, "seq": 7, "venues": {}, '
        '"freshestAgeMs": 12}\n'
        "\n"
    )
    router.get("/v1/prices/stream").mock(
        return_value=httpx.Response(
            200, text=body, headers={"Content-Type": "text/event-stream"}
        )
    )

    async def main():
        async with AsyncSquidlorClient(max_retries=0) as client:
            feeds = await client.list_feeds()
            messages = [m async for m in client.stream_prices(symbols="ETH")]
            return feeds, messages

    feeds, messages = asyncio.run(main())
    assert feeds.count == 2
    assert len(messages) == 1
    assert messages[0].data.symbol == "ETH"
