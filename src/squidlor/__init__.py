"""Python client for the Squidlor Aggregator REST API.

Squidlor is a price-oracle network. Its REST API exposes the on-chain
aggregator state as JSON: live feed medians with per-source breakdowns,
recorded history, OHLC candles, a per-source audit trail, provider
scorecards, point-in-time reads with Merkle proofs, a 1-second realtime
off-chain price feed, and a permanent daily price book.

The API works without a key; an optional ``sq_live_...`` key raises rate
limits. See https://docs.squidlor.com/api for the full reference and the
machine-readable spec at https://api.squidlor.com/aggregator/openapi.json.

Example::

    from squidlor import SquidlorClient

    with SquidlorClient() as client:
        print(client.get_value("BTC/USD").value)
"""

from .client import (
    DEFAULT_BASE_URL,
    DEFAULT_CHAIN,
    AsyncSquidlorClient,
    ResponseInfo,
    SquidlorClient,
)
from .errors import (
    AuthenticationError,
    NotFoundError,
    RateLimitError,
    ServiceUnavailableError,
    SquidlorApiError,
    SquidlorError,
    SquidlorTransportError,
)

__version__ = "0.1.0"

__all__ = [
    "DEFAULT_BASE_URL",
    "DEFAULT_CHAIN",
    "AsyncSquidlorClient",
    "AuthenticationError",
    "NotFoundError",
    "RateLimitError",
    "ResponseInfo",
    "ServiceUnavailableError",
    "SquidlorApiError",
    "SquidlorClient",
    "SquidlorError",
    "SquidlorTransportError",
    "__version__",
]
