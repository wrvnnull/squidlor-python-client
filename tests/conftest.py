"""Shared fixtures and sample payloads (shapes taken from the API's own
OpenAPI examples at https://api.squidlor.com/aggregator/openapi.json)."""

import os

# The test-suite never touches the network (respx mocks the transport), and
# some sandboxes export proxy variables that httpx cannot parse. Drop them
# for the test process so client construction is hermetic.
for _var in (
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "ALL_PROXY",
    "NO_PROXY",
    "http_proxy",
    "https_proxy",
    "all_proxy",
    "no_proxy",
):
    os.environ.pop(_var, None)

import pytest
import respx

from squidlor import SquidlorClient

BASE = "https://api.squidlor.com/aggregator"

ADDR1 = "0x94800f5Cebb5677F1855e9C9024b1Bc9685b60AF"
ADDR2 = "0x7D8E02C7d2Ee80c75EFF199B8AD64522C4a88b91"
OWNER = "0x85BEaB2DF9Aa3427382246013f9Fb2047C712765"
EVENT_ID = "0x9c3f1a7b5d2e48f0a6b1c2d3e4f5a6b7c8d9e0f1a2b3c4d5e6f7a8b9c0d1e2f3"

SERVICE_INFO = {
    "name": "squidlor-aggregator-api",
    "version": "1.0.0",
    "endpoints": {"GET /health": "service health"},
    "chains": ["arc"],
    "auth": {"required": False, "header": "Authorization: Bearer sq_live_..."},
    "openapi": "/openapi.json",
}

FEED_LIST = {
    "chainId": 5042002,
    "count": 2,
    "feeds": [
        {
            "chainId": 5042002,
            "pair": "BTC/USD",
            "aggregator": ADDR1,
            "description": "BTC/USD",
            "median": "63460.28",
            "healthyCount": 2,
            "totalSources": 2,
            "freshestUpdatedAt": 1785974400,
        },
        {
            "chainId": 5042002,
            "pair": "NVDA/USD",
            "aggregator": ADDR2,
            "description": "NVDA/USD",
            "totalSources": 1,
            "peekError": "execution reverted: NotEnoughHealthySources()",
        },
    ],
    "cachedAt": "2026-08-04T12:00:00.000Z",
}

FEED_DETAIL = {
    "chainId": 5042002,
    "pair": "BTC/USD",
    "aggregator": ADDR1,
    "description": "BTC/USD",
    "decimals": 8,
    "owner": OWNER,
    "selectionMode": "MEDIAN",
    "minHealthySources": 1,
    "defaultMaxStaleness": 3600,
    "latestRoundId": "4128",
    "median": "63460.28",
    "medianRaw": "6346028000000",
    "freshestUpdatedAt": 1785974400,
    "healthyCount": 2,
    "sources": [
        {
            "index": 0,
            "adapter": ADDR2,
            "name": "squidlor:BTC/USD",
            "enabled": True,
            "maxStaleness": 3600,
            "price": "63460.28",
            "priceRaw": "6346028000000",
            "updatedAt": 1785974400,
            "isStale": False,
        },
        {
            "index": 1,
            "adapter": ADDR1,
            "name": "pyth:BTC/USD",
            "enabled": True,
            "maxStaleness": 0,
            "error": "read failed",
            "isStale": True,
        },
    ],
    "cachedAt": "2026-08-04T12:00:00.000Z",
}

FEED_VALUE = {
    "pair": "BTC/USD",
    "chainId": 5042002,
    "value": "63460.28",
    "valueRaw": "6346028000000",
    "decimals": 8,
    "healthyCount": 2,
    "updatedAt": 1785974400,
}

LEGACY_VALUE = dict(
    FEED_VALUE, ok=True, totalSources=2, mode="MEDIAN"
)

CONSTITUENTS = {
    "chainId": 5042002,
    "pair": "NVDA/USD",
    "onChainSquidlor": {
        "price": "181.44",
        "updatedAt": 1785970800,
        "ageHours": 1,
        "isStale": False,
    },
    "symbol": "NVDA",
    "liveOffChainMedian": 181.52,
    "contributors": ["yahoo", "nasdaq"],
    "sources": [
        {"name": "yahoo", "price": 181.5},
        {"name": "nasdaq", "price": 181.54},
        {"name": "finnhub", "error": "no FINNHUB_API_KEY configured"},
    ],
    "warning": "liveOffChainMedian is what Squidlor WOULD publish if it pushed right now.",
    "asOf": "2026-08-04T12:00:00.000Z",
}

HISTORY = {
    "chainId": 5042002,
    "pair": "BTC/USD",
    "interval": "1h",
    "count": 2,
    "points": [
        {
            "bucket": "2026-08-04T11:00:00.000Z",
            "ts": "2026-08-04T11:59:00.000Z",
            "median": "63390.04",
            "medianNum": 63390.04,
            "healthyCount": 2,
        },
        {
            "bucket": "2026-08-04T12:00:00.000Z",
            "ts": "2026-08-04T12:00:00.000Z",
            "median": "63460.28",
            "medianNum": 63460.28,
            "healthyCount": 2,
        },
    ],
}

OHLC = {
    "chainId": 5042002,
    "pair": "BTC/USD",
    "interval": "1h",
    "count": 1,
    "candles": [
        {
            "t": "2026-08-04T11:00:00.000Z",
            "open": 63310.5,
            "high": 63498.02,
            "low": 63290.77,
            "close": 63451.9,
            "samples": 60,
        }
    ],
}

AUDIT = {
    "chainId": 5042002,
    "pair": "BTC/USD",
    "count": 1,
    "rounds": [
        {
            "chainId": 5042002,
            "pair": "BTC/USD",
            "ts": "2026-08-04T11:43:00.000Z",
            "decimals": 8,
            "selectionMode": "MEDIAN",
            "median": "63460.28",
            "medianNum": 63460.28,
            "medianRaw": "6346028000000",
            "healthyCount": 2,
            "freshestUpdatedAt": 1785973380,
            "maxAbsDeviationBps": 142,
            "flagged": True,
            "flagReasons": ["deviation 142bps > 100bps on pyth:BTC/USD"],
            "sources": [
                {
                    "index": 0,
                    "adapter": ADDR2,
                    "name": "squidlor:BTC/USD",
                    "enabled": True,
                    "price": "63460.28",
                    "priceNum": 63460.28,
                    "updatedAt": 1785973380,
                    "isStale": False,
                    "deviationBps": 0,
                },
                {
                    "index": 1,
                    "adapter": ADDR1,
                    "name": "pyth:BTC/USD",
                    "enabled": True,
                    "price": "62558.10",
                    "priceNum": 62558.1,
                    "updatedAt": 1785973200,
                    "isStale": False,
                    "deviationBps": 142,
                },
            ],
        }
    ],
}

POINT_IN_TIME = {
    "chainId": 5042002,
    "pair": "BTC/USD",
    "requestedAt": "2026-08-04T11:43:30.000Z",
    "offsetSeconds": -30,
    "observation": AUDIT["rounds"][0],
}

PROOF = dict(
    POINT_IN_TIME,
    root="0x" + "ab" * 32,
    leaf="0x" + "cd" * 32,
    proof=["0x" + "ef" * 32],
    anchorTx="0x" + "12" * 32,
)

PROVIDERS = {
    "chainId": 5042002,
    "providers": [
        {
            "name": "pyth:BTC/USD",
            "provider": "pyth",
            "kind": "oracle",
            "rounds": 10080,
            "freshRate": 0.995,
            "staleRate": 0.004,
            "errorRate": 0.001,
            "outlierRate": 0.02,
            "deviation": {"median": 3.1, "p95": 42.0, "max": 142.0},
            "worst": {"ts": "2026-08-04T11:43:00.000Z", "deviationBps": 142},
        }
    ],
    "summary": {"reliable": ["pyth:BTC/USD"], "mostlyStale": [], "neverFresh": []},
}

RANDOMNESS = {
    "chainId": 5042002,
    "contract": "0x0FC1feC8083a287f4508c76e922757c2A98e7E75",
    "entropy": "0x7698E925FfC29655576D0b361D75Af579e20AdAc",
    "provider": "0x52DeaA1c84233F7bb8C8A45baeDE41091c616506",
    "owner": OWNER,
    "feeWei": "105000000000000",
    "feeEth": "0.000105",
    "totalRequests": "128",
    "recentRequests": [
        {
            "sequenceNumber": "128",
            "requester": OWNER,
            "randomness": "0x2f1b9c8ad4e6f70518293a4b5c6d7e8f90a1b2c3d4e5f60718293a4b5c6d7e8f",
            "randomnessDecimal": (
                "21276231290618296103131363832566119171172530884108358434107856409231428983951"
            ),
            "requestedAt": 1785974280,
            "fulfilledAt": 1785974292,
            "fulfilled": True,
        },
        {
            "sequenceNumber": "127",
            "requester": OWNER,
            "requestedAt": 1785974100,
            "fulfilled": False,
        },
    ],
    "cachedAt": "2026-08-04T12:00:00.000Z",
}

EVENT = {
    "eventId": EVENT_ID,
    "question": "Will BTC close above $60,000 on 2026-08-31?",
    "registeredAt": 1785888000,
    "livenessSeconds": 7200,
    "aggregated": {"outcome": "YES", "outcomeCode": 1, "resolvedCount": 2, "totalEnabled": 2},
    "perSource": [
        {
            "sourceIndex": 0,
            "sourceName": "squidlor-resolver",
            "outcome": "YES",
            "outcomeCode": 1,
            "resolved": True,
            "resolvedAt": 1785974000,
            "enabled": True,
            "adapter": "0xD79AA11e81c9d3013B30DD71d9cba8977a9518BF",
        }
    ],
    "cachedAt": "2026-08-04T12:00:00.000Z",
}

EVENTS_LIST = {
    "chainId": 5042002,
    "aggregator": "0x67ff83c40B0338518B0781466EA3cB092002BbB4",
    "resolver": "0xD79AA11e81c9d3013B30DD71d9cba8977a9518BF",
    "mode": "MAJORITY",
    "minHealthy": 1,
    "sourceCount": 2,
    "events": [EVENT],
    "cachedAt": "2026-08-04T12:00:00.000Z",
}

PRICE_TICK = {
    "symbol": "BTC",
    "price": 64919.98,
    "priceRaw": "6491998000000",
    "decimals": 8,
    "ts": 1785958022007,
    "seq": 302,
    "venues": {"coinbase": 64867.34, "gate": 64920.5},
    "freshestAgeMs": 28,
    "ageMs": 335,
    "stale": False,
}

PRICE_LIST = {
    "count": 1,
    "engineAgeMs": 341,
    "prices": [PRICE_TICK],
    "asOf": "2026-08-04T12:00:00.000Z",
}

DAILY_PRICE = {
    "assetClass": "crypto",
    "symbol": "BTC",
    "quote": "USD",
    "day": "2026-08-27",
    "at": "2026-08-27T00:00:00.000Z",
    "observedAt": "2026-08-27T00:00:00.812Z",
    "offsetMs": 812,
    "price": 79023.75,
    "priceRaw": "7902375000000",
    "decimals": 8,
    "source": "price-stream",
    "contributors": ["coinbase", "gate"],
    "contributorCount": 2,
    "stale": False,
}

DAILY_BOARD = {
    "day": "2026-08-27",
    "at": "2026-08-27T00:00:00.000Z",
    "count": 1,
    "prices": [DAILY_PRICE],
}

DAILY_SERIES = {
    "symbol": "BTC",
    "assetClass": "crypto",
    "count": 1,
    "from": "2026-08-01",
    "to": "2026-08-27",
    "prices": [DAILY_PRICE],
}

DAILY_SNAPSHOT = {
    "symbol": "BTC",
    "day": "2026-08-27",
    "at": "2026-08-27T00:00:00.000Z",
    "price": DAILY_PRICE,
    "alsoStored": [],
}

DAILY_COVERAGE = {
    "classes": [
        {
            "assetClass": "crypto",
            "rows": 41230,
            "symbolCount": 203,
            "firstDay": "2020-01-01",
            "lastDay": "2026-08-27",
        }
    ],
    "recentGaps": {"window": "2026-07-28..2026-08-27", "missingDays": ["2026-08-19"]},
    "note": "ok",
}

RATE_HEADERS = {
    "X-RateLimit-Limit": "30",
    "X-RateLimit-Remaining": "29",
    "X-RateLimit-Reset": "42",
    "X-Squidlor-Tier": "anon",
}


@pytest.fixture
def router():
    with respx.mock(base_url=BASE, assert_all_called=False) as mock:
        yield mock


@pytest.fixture
def client():
    with SquidlorClient(max_retries=0) as c:
        yield c
