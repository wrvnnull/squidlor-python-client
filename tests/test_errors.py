"""Error-mapping and retry behaviour."""

import httpx
import pytest

from squidlor import SquidlorClient
from squidlor.errors import (
    AuthenticationError,
    NotFoundError,
    RateLimitError,
    ServiceUnavailableError,
    SquidlorApiError,
    SquidlorTransportError,
)

from .conftest import FEED_VALUE


def test_404_plain_message(router, client):
    router.get("/v1/arc/feeds/DOGE_USD").mock(
        return_value=httpx.Response(
            404, json={"message": "Feed not found: DOGE/USD on chain 5042002"}
        )
    )
    with pytest.raises(NotFoundError) as excinfo:
        client.get_feed("DOGE/USD")
    err = excinfo.value
    assert err.status == 404
    assert err.code is None  # route-guard errors carry only a message
    assert "DOGE/USD" in err.message


def test_401_invalid_api_key(router):
    router.get("/health").mock(
        return_value=httpx.Response(
            401,
            json={
                "code": "INVALID_API_KEY",
                "message": "This API key is not valid or has been revoked.",
            },
        )
    )
    with SquidlorClient(api_key="sq_live_bad", max_retries=0) as keyed:
        with pytest.raises(AuthenticationError) as excinfo:
            keyed.health()
    assert excinfo.value.code == "INVALID_API_KEY"
    assert excinfo.value.status == 401


def test_429_rate_limit_carries_retry_after(router, client):
    router.get("/v1/arc/feeds").mock(
        return_value=httpx.Response(
            429,
            json={
                "code": "RATE_LIMITED",
                "message": "Anonymous requests are limited to 30/min.",
                "retryAfterSec": 42,
                "tier": "anon",
            },
            headers={"Retry-After": "42", "X-Squidlor-Tier": "anon"},
        )
    )
    with pytest.raises(RateLimitError) as excinfo:
        client.list_feeds()
    err = excinfo.value
    assert err.code == "RATE_LIMITED"
    assert err.retry_after_sec == 42
    assert err.tier == "anon"
    assert isinstance(err, SquidlorApiError)


def test_503_value_unavailable(router, client):
    router.get("/v1/arc/feeds/BTC_USD/value").mock(
        return_value=httpx.Response(
            503,
            json={
                "pair": "BTC/USD",
                "chainId": 5042002,
                "error": "execution reverted: NotEnoughHealthySources()",
            },
        )
    )
    with pytest.raises(ServiceUnavailableError) as excinfo:
        client.get_value("BTC/USD")
    assert excinfo.value.status == 503
    assert "NotEnoughHealthySources" in excinfo.value.message


def test_400_invalid_interval(router, client):
    router.get("/v1/arc/feeds/BTC_USD/history").mock(
        return_value=httpx.Response(
            400, json={"message": "invalid interval: 2h. Use one of 1m, 5m, 15m, 1h, 4h, 1d"}
        )
    )
    with pytest.raises(SquidlorApiError) as excinfo:
        client.get_history("BTC/USD", interval="2h")
    assert excinfo.value.status == 400
    assert type(excinfo.value) is SquidlorApiError


def test_retry_on_500_then_success(router):
    route = router.get("/v1/arc/feeds/BTC_USD/value")
    route.mock(
        side_effect=[
            httpx.Response(500, json={"message": "upstream RPC failure"}),
            httpx.Response(200, json=FEED_VALUE),
        ]
    )
    with SquidlorClient(max_retries=1, backoff_factor=0) as retrying:
        value = retrying.get_value("BTC/USD")
    assert value.value is not None
    assert len(route.calls) == 2


def test_no_retry_on_404(router, client):
    route = router.get("/v1/arc/feeds/DOGE_USD/value").mock(
        return_value=httpx.Response(404, json={"message": "Feed not found"})
    )
    with pytest.raises(NotFoundError):
        client.get_value("DOGE/USD")
    assert len(route.calls) == 1


def test_transport_error(router, client):
    router.get("/health").mock(side_effect=httpx.ConnectError("boom"))
    with pytest.raises(SquidlorTransportError) as excinfo:
        client.health()
    assert excinfo.value.original is not None
