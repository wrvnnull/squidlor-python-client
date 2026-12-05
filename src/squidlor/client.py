"""HTTP client for the Squidlor Aggregator REST API.

The API is a public, keyless-first read layer over Squidlor's on-chain
oracle contracts, served at ``https://api.squidlor.com/aggregator``. Every
endpoint works without a key; an optional key (``sq_live_...``) raises rate
limits and unlocks longer history lookback.

Quick start::

    from squidlor import SquidlorClient

    with SquidlorClient() as client:
        value = client.get_value("BTC/USD")          # on-chain median
        print(value.value, value.healthy_count)

    # With a key:
    client = SquidlorClient(api_key="sq_live_...")

An :class:`AsyncSquidlorClient` with the same methods is also provided.

Errors raise :class:`~squidlor.errors.SquidlorApiError` (or a subclass)
carrying ``status``, ``code`` and ``retry_after_sec`` — mirroring the API's
error bodies and the official TypeScript SDK's ``SquidlorApiError``.

.. warning::
    Never use this API as the price input to on-chain logic. It is an HTTP
    endpoint: responses are cached for ~10 seconds and can be intercepted.
    For contracts, read the aggregator directly. This client is for
    dashboards, bots, analytics and agents.
"""

from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Any, AsyncIterator, Dict, Iterator, List, Optional, Union

import httpx

from . import models
from .errors import (
    AuthenticationError,
    NotFoundError,
    RateLimitError,
    ServiceUnavailableError,
    SquidlorApiError,
    SquidlorTransportError,
)

DEFAULT_BASE_URL = "https://api.squidlor.com/aggregator"
DEFAULT_CHAIN = "arc"
DEFAULT_TIMEOUT = 10.0

TimeLike = Union[str, int, float, datetime]
DayLike = Union[str, int, float, date, datetime]
SymbolsLike = Union[str, List[str]]

_RETRYABLE_STATUSES = {429, 500, 502, 503, 504}
_INTERVALS = ("1m", "5m", "15m", "1h", "4h", "1d")


@dataclass
class ResponseInfo:
    """Rate-limit / freshness headers from the most recent response.

    Mirrors the headers every ``/v1`` response carries: ``X-RateLimit-*``,
    ``X-Squidlor-Tier``, ``X-Squidlor-Key-Unverified`` and, on history-like
    endpoints, ``X-History-Clamped`` / ``X-History-Lookback-Days``.
    """

    rate_limit: Optional[int] = None
    rate_remaining: Optional[int] = None
    rate_reset: Optional[int] = None
    tier: Optional[str] = None
    key_unverified: bool = False
    history_clamped: bool = False
    history_lookback_days: Optional[int] = None

    @classmethod
    def from_headers(cls, headers: httpx.Headers) -> "ResponseInfo":
        def _i(name: str) -> Optional[int]:
            raw = headers.get(name)
            try:
                return int(raw) if raw is not None else None
            except ValueError:
                return None

        return cls(
            rate_limit=_i("x-ratelimit-limit"),
            rate_remaining=_i("x-ratelimit-remaining"),
            rate_reset=_i("x-ratelimit-reset"),
            tier=headers.get("x-squidlor-tier"),
            key_unverified=headers.get("x-squidlor-key-unverified") == "true",
            history_clamped=headers.get("x-history-clamped") == "true",
            history_lookback_days=_i("x-history-lookback-days"),
        )


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def _pair(pair: str) -> str:
    """Normalise ``BTC/USD`` -> ``BTC_USD`` (the path form)."""
    return pair.replace("/", "_").upper()


def _symbols(symbols: SymbolsLike) -> str:
    if isinstance(symbols, str):
        return symbols.upper()
    return ",".join(s.strip().upper() for s in symbols)


def _format_time(value: TimeLike) -> str:
    """Format a from/to bound the way the API accepts: unix seconds, unix
    milliseconds, or ISO-8601."""
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    if isinstance(value, (int, float)):
        return str(int(value))
    return str(value)


def _format_day(value: DayLike) -> str:
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(float(value), tz=timezone.utc).date().isoformat()
    return str(value)


def _clean(params: Dict[str, Any]) -> Dict[str, Any]:
    return {k: v for k, v in params.items() if v is not None}


def _error_from_response(
    status: int, headers: httpx.Headers, body_text: str
) -> SquidlorApiError:
    message: Optional[str] = None
    code: Optional[str] = None
    retry_after: Optional[int] = None
    try:
        body = json.loads(body_text) if body_text else None
    except (ValueError, TypeError):
        body = None
    if isinstance(body, dict):
        message = body.get("message") or body.get("error")
        code = body.get("code")
        raw_retry = body.get("retryAfterSec")
        if raw_retry is not None:
            try:
                retry_after = int(raw_retry)
            except (TypeError, ValueError):
                retry_after = None
    if retry_after is None:
        raw_header = headers.get("retry-after")
        if raw_header is not None:
            try:
                retry_after = int(raw_header)
            except ValueError:
                retry_after = None
    if not message:
        message = body_text.strip() or f"HTTP {status}"
    tier = headers.get("x-squidlor-tier")
    exc_type = SquidlorApiError
    if status == 401:
        exc_type = AuthenticationError
    elif status == 404:
        exc_type = NotFoundError
    elif status == 429:
        exc_type = RateLimitError
    elif status == 503:
        exc_type = ServiceUnavailableError
    return exc_type(
        message, status=status, code=code, retry_after_sec=retry_after, tier=tier
    )


def _parse_stream_data(event: str, payload: Any) -> models.StreamMessage:
    if event == "tick" and isinstance(payload, dict):
        return models.StreamMessage(event=event, data=models.PriceTick.from_dict(payload))
    if event == "snapshot" and isinstance(payload, dict):
        parsed = models.PriceList.from_dict(payload)
        if parsed.count == 0:
            parsed.count = len(parsed.prices)
        return models.StreamMessage(event=event, data=parsed)
    return models.StreamMessage(event=event, data=payload)


class _Base:
    def __init__(
        self,
        base_url: str = DEFAULT_BASE_URL,
        *,
        api_key: Optional[str] = None,
        timeout: float = DEFAULT_TIMEOUT,
        max_retries: int = 2,
        backoff_factor: float = 0.5,
        headers: Optional[Dict[str, str]] = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout
        self.max_retries = max_retries
        self.backoff_factor = backoff_factor
        self.last_response: Optional[ResponseInfo] = None
        self._extra_headers = dict(headers or {})

    def _headers(self) -> Dict[str, str]:
        headers = {"Accept": "application/json", **self._extra_headers}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def _backoff(self, attempt: int, retry_after: Optional[int]) -> float:
        if retry_after is not None:
            return float(retry_after)
        return min(self.backoff_factor * (2**attempt), 8.0)


# ---------------------------------------------------------------------------
# Synchronous client
# ---------------------------------------------------------------------------


class SquidlorClient(_Base):
    """Synchronous Squidlor API client.

    Args:
        base_url: API root. Defaults to the production deployment,
            ``https://api.squidlor.com/aggregator``.
        api_key: Optional ``sq_live_...`` key from https://build.squidlor.com.
            Sent as ``Authorization: Bearer <key>``. Without a key you are
            the anonymous tier (30 requests/minute, 30 days of history).
        timeout: Per-request timeout in seconds (the docs suggest "a few
            seconds"; live reads make on-chain calls).
        max_retries: Retries on 429/5xx responses and transport errors,
            with exponential backoff (honouring ``Retry-After``).
        transport: Optional ``httpx`` transport (used by the test-suite).

    After every call, ``client.last_response`` holds the rate-limit and
    freshness headers of the most recent response.
    """

    def __init__(self, *args: Any, transport: Optional[httpx.BaseTransport] = None, **kwargs: Any):
        super().__init__(*args, **kwargs)
        self._http = httpx.Client(
            base_url=self.base_url,
            headers=self._headers(),
            timeout=self.timeout,
            transport=transport,
        )

    # -- plumbing -----------------------------------------------------------

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> "SquidlorClient":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    def _get_json(self, path: str, params: Optional[Dict[str, Any]] = None) -> Any:
        params = _clean(params or {})
        attempt = 0
        while True:
            try:
                resp = self._http.get(path, params=params)
            except httpx.HTTPError as exc:
                if attempt < self.max_retries:
                    time.sleep(self._backoff(attempt, None))
                    attempt += 1
                    continue
                raise SquidlorTransportError(
                    f"request to {path} failed: {exc}", original=exc
                ) from exc
            self.last_response = ResponseInfo.from_headers(resp.headers)
            if resp.status_code < 400:
                return resp.json()
            error = _error_from_response(resp.status_code, resp.headers, resp.text)
            if resp.status_code in _RETRYABLE_STATUSES and attempt < self.max_retries:
                time.sleep(self._backoff(attempt, error.retry_after_sec))
                attempt += 1
                continue
            raise error

    # -- meta ---------------------------------------------------------------

    def service_info(self) -> models.ServiceInfo:
        """``GET /`` — service discovery: endpoints, chains, live limits."""
        return models.ServiceInfo.from_dict(self._get_json("/"))

    def health(self) -> models.Health:
        """``GET /health`` — service liveness (not feed health)."""
        return models.Health.from_dict(self._get_json("/health"))

    def metering_health(self) -> models.MeteringHealth:
        """``GET /health/metering`` — metering subsystem diagnostics."""
        return models.MeteringHealth.from_dict(self._get_json("/health/metering"))

    # -- feeds (chain-scoped) -------------------------------------------------

    def list_feeds(self, chain: Union[str, int] = DEFAULT_CHAIN) -> models.FeedList:
        """``GET /v1/{chain}/feeds`` — every configured feed with a summary."""
        return models.FeedList.from_dict(self._get_json(f"/v1/{chain}/feeds"))

    def get_feed(
        self, pair: str, chain: Union[str, int] = DEFAULT_CHAIN
    ) -> models.FeedDetail:
        """``GET /v1/{chain}/feeds/{pair}`` — full state, incl. every source."""
        return models.FeedDetail.from_dict(
            self._get_json(f"/v1/{chain}/feeds/{_pair(pair)}")
        )

    def get_value(
        self, pair: str, chain: Union[str, int] = DEFAULT_CHAIN
    ) -> models.FeedValue:
        """``GET /v1/{chain}/feeds/{pair}/value`` — just the number.

        Raises :class:`~squidlor.errors.ServiceUnavailableError` (503) when
        the feed's aggregate cannot be read right now — the feed exists but
        has no usable answer. Never treat a missing value as zero.
        """
        return models.FeedValue.from_dict(
            self._get_json(f"/v1/{chain}/feeds/{_pair(pair)}/value")
        )

    def get_constituents(
        self, pair: str, chain: Union[str, int] = DEFAULT_CHAIN
    ) -> models.Constituents:
        """``GET /v1/{chain}/feeds/{pair}/constituents`` — the live quotes
        behind Squidlor's own equity leg. USD equity pairs only."""
        return models.Constituents.from_dict(
            self._get_json(f"/v1/{chain}/feeds/{_pair(pair)}/constituents")
        )

    def get_history(
        self,
        pair: str,
        chain: Union[str, int] = DEFAULT_CHAIN,
        *,
        from_: Optional[TimeLike] = None,
        to: Optional[TimeLike] = None,
        interval: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> models.History:
        """``GET /v1/{chain}/feeds/{pair}/history`` — sampled median series,
        oldest-first. ``interval`` is one of ``1m, 5m, 15m, 1h, 4h, 1d``;
        omit it for raw samples."""
        params = {
            "from": _format_time(from_) if from_ is not None else None,
            "to": _format_time(to) if to is not None else None,
            "interval": interval,
            "limit": limit,
        }
        return models.History.from_dict(
            self._get_json(f"/v1/{chain}/feeds/{_pair(pair)}/history", params)
        )

    def get_ohlc(
        self,
        pair: str,
        chain: Union[str, int] = DEFAULT_CHAIN,
        *,
        from_: Optional[TimeLike] = None,
        to: Optional[TimeLike] = None,
        interval: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> models.Ohlc:
        """``GET /v1/{chain}/feeds/{pair}/ohlc`` — OHLC candles (default
        interval ``1h``), oldest-first."""
        params = {
            "from": _format_time(from_) if from_ is not None else None,
            "to": _format_time(to) if to is not None else None,
            "interval": interval,
            "limit": limit,
        }
        return models.Ohlc.from_dict(
            self._get_json(f"/v1/{chain}/feeds/{_pair(pair)}/ohlc", params)
        )

    def get_audit(
        self,
        pair: str,
        chain: Union[str, int] = DEFAULT_CHAIN,
        *,
        from_: Optional[TimeLike] = None,
        to: Optional[TimeLike] = None,
        limit: Optional[int] = None,
        source: Optional[str] = None,
        flagged: bool = False,
    ) -> models.AuditTrail:
        """``GET /v1/{chain}/feeds/{pair}/audit`` — per-source audit trail,
        newest-first. ``flagged=True`` returns only rounds the recorder
        marked anomalous; ``source`` filters each round's sources by a
        case-insensitive substring of the adapter name."""
        params = {
            "from": _format_time(from_) if from_ is not None else None,
            "to": _format_time(to) if to is not None else None,
            "limit": limit,
            "source": source,
            "flagged": "true" if flagged else None,
        }
        return models.AuditTrail.from_dict(
            self._get_json(f"/v1/{chain}/feeds/{_pair(pair)}/audit", params)
        )

    def get_price_at(
        self,
        pair: str,
        at: TimeLike,
        chain: Union[str, int] = DEFAULT_CHAIN,
        *,
        tolerance: Optional[int] = None,
    ) -> models.PointInTime:
        """``GET /v1/{chain}/feeds/{pair}/at`` — the recorded observation
        nearest ``at``, with its distance (``offset_seconds``).

        ``tolerance`` (seconds) bounds how far the nearest observation may
        be; outside it the API returns 404 ``NO_OBSERVATION``.
        """
        params = {"at": _format_time(at), "tolerance": tolerance}
        return models.PointInTime.from_dict(
            self._get_json(f"/v1/{chain}/feeds/{_pair(pair)}/at", params)
        )

    def get_price_proof(
        self,
        pair: str,
        at: TimeLike,
        chain: Union[str, int] = DEFAULT_CHAIN,
        *,
        tolerance: Optional[int] = None,
    ) -> models.Proof:
        """``GET /v1/{chain}/feeds/{pair}/at/proof`` — the same observation
        as :meth:`get_price_at`, plus a Merkle proof against a root
        committed on-chain."""
        params = {"at": _format_time(at), "tolerance": tolerance}
        return models.Proof.from_dict(
            self._get_json(f"/v1/{chain}/feeds/{_pair(pair)}/at/proof", params)
        )

    # -- provider scorecards --------------------------------------------------

    def list_providers(
        self,
        chain: Union[str, int] = DEFAULT_CHAIN,
        *,
        from_: Optional[TimeLike] = None,
        to: Optional[TimeLike] = None,
        pair: Optional[str] = None,
    ) -> models.ProviderScorecards:
        """``GET /v1/{chain}/providers`` — scorecards for every source on a
        chain over a window (default: last 7 days)."""
        params = {
            "from": _format_time(from_) if from_ is not None else None,
            "to": _format_time(to) if to is not None else None,
            "pair": _pair(pair) if pair else None,
        }
        return models.ProviderScorecards.from_dict(
            self._get_json(f"/v1/{chain}/providers", params)
        )

    def get_provider(
        self,
        provider: str,
        chain: Union[str, int] = DEFAULT_CHAIN,
        *,
        from_: Optional[TimeLike] = None,
        to: Optional[TimeLike] = None,
        pair: Optional[str] = None,
    ) -> models.ProviderScorecard:
        """``GET /v1/{chain}/providers/{provider}`` — one source's scorecard."""
        params = {
            "from": _format_time(from_) if from_ is not None else None,
            "to": _format_time(to) if to is not None else None,
            "pair": _pair(pair) if pair else None,
        }
        data = self._get_json(f"/v1/{chain}/providers/{provider}", params)
        if isinstance(data, dict) and isinstance(data.get("provider"), dict):
            data = data["provider"]
        elif isinstance(data, dict) and isinstance(data.get("scorecard"), dict):
            data = data["scorecard"]
        return models.ProviderScorecard.from_dict(data)

    # -- randomness & events ----------------------------------------------------

    def get_randomness(
        self, chain: Union[str, int] = DEFAULT_CHAIN, *, limit: Optional[int] = None
    ) -> models.Randomness:
        """``GET /v1/{chain}/randomness`` — randomness contract state plus
        recent requests. 404 on chains with no randomness contract."""
        return models.Randomness.from_dict(
            self._get_json(f"/v1/{chain}/randomness", {"limit": limit})
        )

    def list_events(self, chain: Union[str, int] = DEFAULT_CHAIN) -> models.EventsList:
        """``GET /v1/{chain}/events`` — every registered event-outcome
        question with per-source resolutions and the aggregated outcome."""
        return models.EventsList.from_dict(self._get_json(f"/v1/{chain}/events"))

    def get_event(
        self, event_id: str, chain: Union[str, int] = DEFAULT_CHAIN
    ) -> models.Event:
        """``GET /v1/{chain}/events/{eventId}`` — full state of one event."""
        return models.Event.from_dict(self._get_json(f"/v1/{chain}/events/{event_id}"))

    # -- realtime prices (off-chain) --------------------------------------------

    def list_prices(self, symbols: Optional[SymbolsLike] = None) -> models.PriceList:
        """``GET /v1/prices`` — realtime off-chain medians (1s cadence) for
        every streamed symbol, or only ``symbols`` when given.

        This is NOT the value a contract reads; use the feeds endpoints for
        anything that must agree with on-chain state.
        """
        params = {"symbols": _symbols(symbols) if symbols else None}
        return models.PriceList.from_dict(self._get_json("/v1/prices", params))

    def get_price(self, symbol: str) -> models.PriceTick:
        """``GET /v1/prices/{symbol}`` — realtime median for one symbol."""
        return models.PriceTick.from_dict(
            self._get_json(f"/v1/prices/{symbol.strip().upper()}")
        )

    def stream_prices(
        self, symbols: Optional[SymbolsLike] = None, *, events: bool = True
    ) -> Iterator[models.StreamMessage]:
        """``GET /v1/prices/stream`` — Server-Sent Events: one ``tick`` per
        symbol per second, preceded by a ``snapshot`` frame.

        Yields :class:`~squidlor.models.StreamMessage` items whose ``data``
        is a :class:`~squidlor.models.PriceTick` (ticks), a
        :class:`~squidlor.models.PriceList` (snapshot) or a dict (``event``
        frames: deviation / stale / recovered). Set ``events=False`` to
        suppress ``event`` frames. At most 5 concurrent streams per caller —
        filter with ``symbols`` instead of opening several connections.
        """
        params = _clean(
            {
                "symbols": _symbols(symbols) if symbols else None,
                "events": None if events else "false",
            }
        )
        try:
            with self._http.stream("GET", "/v1/prices/stream", params=params) as resp:
                self.last_response = ResponseInfo.from_headers(resp.headers)
                if resp.status_code >= 400:
                    resp.read()
                    raise _error_from_response(resp.status_code, resp.headers, resp.text)
                event_name = "message"
                data_lines: List[str] = []
                for line in resp.iter_lines():
                    if line == "":
                        if data_lines:
                            yield _parse_stream_data(
                                event_name, json.loads("\n".join(data_lines))
                            )
                        event_name = "message"
                        data_lines = []
                    elif line.startswith("event:"):
                        event_name = line[len("event:") :].strip()
                    elif line.startswith("data:"):
                        data_lines.append(line[len("data:") :].lstrip())
                if data_lines:
                    yield _parse_stream_data(event_name, json.loads("\n".join(data_lines)))
        except httpx.HTTPError as exc:
            raise SquidlorTransportError(
                f"price stream failed: {exc}", original=exc
            ) from exc

    # -- daily price book ---------------------------------------------------------

    def daily_coverage(self) -> models.DailyCoverage:
        """``GET /v1/daily/coverage`` — what the daily price book holds:
        per-class row counts and the gaps in the last 30 days. Call this
        before charting a daily series."""
        return models.DailyCoverage.from_dict(self._get_json("/v1/daily/coverage"))

    def daily_board(
        self,
        *,
        day: Optional[DayLike] = None,
        asset_class: Optional[str] = None,
        chain: Optional[Union[str, int]] = None,
        symbols: Optional[SymbolsLike] = None,
        limit: Optional[int] = None,
    ) -> models.DailyBoard:
        """``GET /v1/daily`` — every asset at one 00:00 UTC boundary
        (defaults to the most recent day held). ``asset_class`` is one of
        ``crypto``, ``equity``, ``onchain``."""
        params = {
            "day": _format_day(day) if day is not None else None,
            "class": asset_class,
            "chain": str(chain) if chain is not None else None,
            "symbols": _symbols(symbols) if symbols else None,
            "limit": limit,
        }
        return models.DailyBoard.from_dict(self._get_json("/v1/daily", params))

    def daily_series(
        self,
        symbol: str,
        *,
        asset_class: Optional[str] = None,
        chain: Optional[Union[str, int]] = None,
        from_: Optional[DayLike] = None,
        to: Optional[DayLike] = None,
        limit: Optional[int] = None,
    ) -> models.DailySeries:
        """``GET /v1/daily/{symbol}`` — daily 00:00 UTC series for one
        asset, oldest-first. ``symbol`` is a ticker (``BTC``) for off-chain
        rows or a pair (``BTC_USD``) for on-chain ones."""
        params = {
            "class": asset_class,
            "chain": str(chain) if chain is not None else None,
            "from": _format_day(from_) if from_ is not None else None,
            "to": _format_day(to) if to is not None else None,
            "limit": limit,
        }
        return models.DailySeries.from_dict(
            self._get_json(f"/v1/daily/{_pair(symbol)}", params)
        )

    def daily_price(
        self,
        symbol: str,
        day: DayLike,
        *,
        asset_class: Optional[str] = None,
        chain: Optional[Union[str, int]] = None,
    ) -> models.DailySnapshot:
        """``GET /v1/daily/{symbol}/{day}`` — one asset at one 00:00 UTC
        boundary. The settlement shape: exact day in, one price out; it
        never substitutes a neighbouring day."""
        params = {
            "class": asset_class,
            "chain": str(chain) if chain is not None else None,
        }
        return models.DailySnapshot.from_dict(
            self._get_json(f"/v1/daily/{_pair(symbol)}/{_format_day(day)}", params)
        )

    # -- legacy routes (deprecated, query-param chain) ---------------------------

    def list_feeds_legacy(self, chain_id: Optional[int] = None) -> models.FeedList:
        """``GET /v1/feeds?chainId=`` — deprecated legacy feed list.
        Prefer :meth:`list_feeds`."""
        return models.FeedList.from_dict(
            self._get_json("/v1/feeds", {"chainId": chain_id})
        )

    def get_feed_legacy(
        self, pair: str, chain_id: Optional[int] = None
    ) -> models.FeedDetail:
        """``GET /v1/feeds/{pair}?chainId=`` — deprecated. Prefer
        :meth:`get_feed`."""
        return models.FeedDetail.from_dict(
            self._get_json(f"/v1/feeds/{_pair(pair)}", {"chainId": chain_id})
        )

    def get_value_legacy(
        self, pair: str, chain_id: Optional[int] = None
    ) -> models.FeedValue:
        """``GET /v1/feeds/{pair}/value?chainId=`` — deprecated legacy value
        (adds ``ok``, ``total_sources`` and ``mode``). Prefer
        :meth:`get_value`."""
        return models.FeedValue.from_dict(
            self._get_json(f"/v1/feeds/{_pair(pair)}/value", {"chainId": chain_id})
        )

    def get_randomness_legacy(
        self, chain_id: Optional[int] = None, *, limit: Optional[int] = None
    ) -> models.Randomness:
        """``GET /v1/randomness?chainId=`` — deprecated. Prefer
        :meth:`get_randomness`."""
        return models.Randomness.from_dict(
            self._get_json("/v1/randomness", {"chainId": chain_id, "limit": limit})
        )

    def list_events_legacy(self, chain_id: Optional[int] = None) -> models.EventsList:
        """``GET /v1/events?chainId=`` — deprecated. Prefer
        :meth:`list_events`."""
        return models.EventsList.from_dict(
            self._get_json("/v1/events", {"chainId": chain_id})
        )

    def get_event_legacy(
        self, event_id: str, chain_id: Optional[int] = None
    ) -> models.Event:
        """``GET /v1/events/{eventId}?chainId=`` — deprecated. Prefer
        :meth:`get_event`."""
        return models.Event.from_dict(
            self._get_json(f"/v1/events/{event_id}", {"chainId": chain_id})
        )


# ---------------------------------------------------------------------------
# Asynchronous client
# ---------------------------------------------------------------------------


class AsyncSquidlorClient(_Base):
    """Async version of :class:`SquidlorClient` with the same methods."""

    def __init__(
        self, *args: Any, transport: Optional[httpx.AsyncBaseTransport] = None, **kwargs: Any
    ):
        super().__init__(*args, **kwargs)
        self._http = httpx.AsyncClient(
            base_url=self.base_url,
            headers=self._headers(),
            timeout=self.timeout,
            transport=transport,
        )

    async def close(self) -> None:
        await self._http.aclose()

    async def __aenter__(self) -> "AsyncSquidlorClient":
        return self

    async def __aexit__(self, *exc: Any) -> None:
        await self.close()

    async def _get_json(self, path: str, params: Optional[Dict[str, Any]] = None) -> Any:
        params = _clean(params or {})
        attempt = 0
        while True:
            try:
                resp = await self._http.get(path, params=params)
            except httpx.HTTPError as exc:
                if attempt < self.max_retries:
                    await asyncio.sleep(self._backoff(attempt, None))
                    attempt += 1
                    continue
                raise SquidlorTransportError(
                    f"request to {path} failed: {exc}", original=exc
                ) from exc
            self.last_response = ResponseInfo.from_headers(resp.headers)
            if resp.status_code < 400:
                return resp.json()
            error = _error_from_response(resp.status_code, resp.headers, resp.text)
            if resp.status_code in _RETRYABLE_STATUSES and attempt < self.max_retries:
                await asyncio.sleep(self._backoff(attempt, error.retry_after_sec))
                attempt += 1
                continue
            raise error

    # -- meta ---------------------------------------------------------------

    async def service_info(self) -> models.ServiceInfo:
        """Async version of :meth:`SquidlorClient.service_info`."""
        return models.ServiceInfo.from_dict(await self._get_json("/"))

    async def health(self) -> models.Health:
        """Async version of :meth:`SquidlorClient.health`."""
        return models.Health.from_dict(await self._get_json("/health"))

    async def metering_health(self) -> models.MeteringHealth:
        """Async version of :meth:`SquidlorClient.metering_health`."""
        return models.MeteringHealth.from_dict(await self._get_json("/health/metering"))

    # -- feeds ----------------------------------------------------------------

    async def list_feeds(self, chain: Union[str, int] = DEFAULT_CHAIN) -> models.FeedList:
        """Async version of :meth:`SquidlorClient.list_feeds`."""
        return models.FeedList.from_dict(await self._get_json(f"/v1/{chain}/feeds"))

    async def get_feed(
        self, pair: str, chain: Union[str, int] = DEFAULT_CHAIN
    ) -> models.FeedDetail:
        """Async version of :meth:`SquidlorClient.get_feed`."""
        return models.FeedDetail.from_dict(
            await self._get_json(f"/v1/{chain}/feeds/{_pair(pair)}")
        )

    async def get_value(
        self, pair: str, chain: Union[str, int] = DEFAULT_CHAIN
    ) -> models.FeedValue:
        """Async version of :meth:`SquidlorClient.get_value`."""
        return models.FeedValue.from_dict(
            await self._get_json(f"/v1/{chain}/feeds/{_pair(pair)}/value")
        )

    async def get_constituents(
        self, pair: str, chain: Union[str, int] = DEFAULT_CHAIN
    ) -> models.Constituents:
        """Async version of :meth:`SquidlorClient.get_constituents`."""
        return models.Constituents.from_dict(
            await self._get_json(f"/v1/{chain}/feeds/{_pair(pair)}/constituents")
        )

    async def get_history(
        self,
        pair: str,
        chain: Union[str, int] = DEFAULT_CHAIN,
        *,
        from_: Optional[TimeLike] = None,
        to: Optional[TimeLike] = None,
        interval: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> models.History:
        """Async version of :meth:`SquidlorClient.get_history`."""
        params = {
            "from": _format_time(from_) if from_ is not None else None,
            "to": _format_time(to) if to is not None else None,
            "interval": interval,
            "limit": limit,
        }
        return models.History.from_dict(
            await self._get_json(f"/v1/{chain}/feeds/{_pair(pair)}/history", params)
        )

    async def get_ohlc(
        self,
        pair: str,
        chain: Union[str, int] = DEFAULT_CHAIN,
        *,
        from_: Optional[TimeLike] = None,
        to: Optional[TimeLike] = None,
        interval: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> models.Ohlc:
        """Async version of :meth:`SquidlorClient.get_ohlc`."""
        params = {
            "from": _format_time(from_) if from_ is not None else None,
            "to": _format_time(to) if to is not None else None,
            "interval": interval,
            "limit": limit,
        }
        return models.Ohlc.from_dict(
            await self._get_json(f"/v1/{chain}/feeds/{_pair(pair)}/ohlc", params)
        )

    async def get_audit(
        self,
        pair: str,
        chain: Union[str, int] = DEFAULT_CHAIN,
        *,
        from_: Optional[TimeLike] = None,
        to: Optional[TimeLike] = None,
        limit: Optional[int] = None,
        source: Optional[str] = None,
        flagged: bool = False,
    ) -> models.AuditTrail:
        """Async version of :meth:`SquidlorClient.get_audit`."""
        params = {
            "from": _format_time(from_) if from_ is not None else None,
            "to": _format_time(to) if to is not None else None,
            "limit": limit,
            "source": source,
            "flagged": "true" if flagged else None,
        }
        return models.AuditTrail.from_dict(
            await self._get_json(f"/v1/{chain}/feeds/{_pair(pair)}/audit", params)
        )

    async def get_price_at(
        self,
        pair: str,
        at: TimeLike,
        chain: Union[str, int] = DEFAULT_CHAIN,
        *,
        tolerance: Optional[int] = None,
    ) -> models.PointInTime:
        """Async version of :meth:`SquidlorClient.get_price_at`."""
        params = {"at": _format_time(at), "tolerance": tolerance}
        return models.PointInTime.from_dict(
            await self._get_json(f"/v1/{chain}/feeds/{_pair(pair)}/at", params)
        )

    async def get_price_proof(
        self,
        pair: str,
        at: TimeLike,
        chain: Union[str, int] = DEFAULT_CHAIN,
        *,
        tolerance: Optional[int] = None,
    ) -> models.Proof:
        """Async version of :meth:`SquidlorClient.get_price_proof`."""
        params = {"at": _format_time(at), "tolerance": tolerance}
        return models.Proof.from_dict(
            await self._get_json(f"/v1/{chain}/feeds/{_pair(pair)}/at/proof", params)
        )

    # -- providers --------------------------------------------------------------

    async def list_providers(
        self,
        chain: Union[str, int] = DEFAULT_CHAIN,
        *,
        from_: Optional[TimeLike] = None,
        to: Optional[TimeLike] = None,
        pair: Optional[str] = None,
    ) -> models.ProviderScorecards:
        """Async version of :meth:`SquidlorClient.list_providers`."""
        params = {
            "from": _format_time(from_) if from_ is not None else None,
            "to": _format_time(to) if to is not None else None,
            "pair": _pair(pair) if pair else None,
        }
        return models.ProviderScorecards.from_dict(
            await self._get_json(f"/v1/{chain}/providers", params)
        )

    async def get_provider(
        self,
        provider: str,
        chain: Union[str, int] = DEFAULT_CHAIN,
        *,
        from_: Optional[TimeLike] = None,
        to: Optional[TimeLike] = None,
        pair: Optional[str] = None,
    ) -> models.ProviderScorecard:
        """Async version of :meth:`SquidlorClient.get_provider`."""
        params = {
            "from": _format_time(from_) if from_ is not None else None,
            "to": _format_time(to) if to is not None else None,
            "pair": _pair(pair) if pair else None,
        }
        data = await self._get_json(f"/v1/{chain}/providers/{provider}", params)
        if isinstance(data, dict) and isinstance(data.get("provider"), dict):
            data = data["provider"]
        elif isinstance(data, dict) and isinstance(data.get("scorecard"), dict):
            data = data["scorecard"]
        return models.ProviderScorecard.from_dict(data)

    # -- randomness & events ------------------------------------------------------

    async def get_randomness(
        self, chain: Union[str, int] = DEFAULT_CHAIN, *, limit: Optional[int] = None
    ) -> models.Randomness:
        """Async version of :meth:`SquidlorClient.get_randomness`."""
        return models.Randomness.from_dict(
            await self._get_json(f"/v1/{chain}/randomness", {"limit": limit})
        )

    async def list_events(
        self, chain: Union[str, int] = DEFAULT_CHAIN
    ) -> models.EventsList:
        """Async version of :meth:`SquidlorClient.list_events`."""
        return models.EventsList.from_dict(await self._get_json(f"/v1/{chain}/events"))

    async def get_event(
        self, event_id: str, chain: Union[str, int] = DEFAULT_CHAIN
    ) -> models.Event:
        """Async version of :meth:`SquidlorClient.get_event`."""
        return models.Event.from_dict(
            await self._get_json(f"/v1/{chain}/events/{event_id}")
        )

    # -- realtime prices -------------------------------------------------------------

    async def list_prices(
        self, symbols: Optional[SymbolsLike] = None
    ) -> models.PriceList:
        """Async version of :meth:`SquidlorClient.list_prices`."""
        params = {"symbols": _symbols(symbols) if symbols else None}
        return models.PriceList.from_dict(await self._get_json("/v1/prices", params))

    async def get_price(self, symbol: str) -> models.PriceTick:
        """Async version of :meth:`SquidlorClient.get_price`."""
        return models.PriceTick.from_dict(
            await self._get_json(f"/v1/prices/{symbol.strip().upper()}")
        )

    async def stream_prices(
        self, symbols: Optional[SymbolsLike] = None, *, events: bool = True
    ) -> AsyncIterator[models.StreamMessage]:
        """Async version of :meth:`SquidlorClient.stream_prices`."""
        params = _clean(
            {
                "symbols": _symbols(symbols) if symbols else None,
                "events": None if events else "false",
            }
        )
        try:
            async with self._http.stream(
                "GET", "/v1/prices/stream", params=params
            ) as resp:
                self.last_response = ResponseInfo.from_headers(resp.headers)
                if resp.status_code >= 400:
                    await resp.aread()
                    raise _error_from_response(resp.status_code, resp.headers, resp.text)
                event_name = "message"
                data_lines: List[str] = []
                async for line in resp.aiter_lines():
                    if line == "":
                        if data_lines:
                            yield _parse_stream_data(
                                event_name, json.loads("\n".join(data_lines))
                            )
                        event_name = "message"
                        data_lines = []
                    elif line.startswith("event:"):
                        event_name = line[len("event:") :].strip()
                    elif line.startswith("data:"):
                        data_lines.append(line[len("data:") :].lstrip())
                if data_lines:
                    yield _parse_stream_data(
                        event_name, json.loads("\n".join(data_lines))
                    )
        except httpx.HTTPError as exc:
            raise SquidlorTransportError(
                f"price stream failed: {exc}", original=exc
            ) from exc

    # -- daily -----------------------------------------------------------------------

    async def daily_coverage(self) -> models.DailyCoverage:
        """Async version of :meth:`SquidlorClient.daily_coverage`."""
        return models.DailyCoverage.from_dict(await self._get_json("/v1/daily/coverage"))

    async def daily_board(
        self,
        *,
        day: Optional[DayLike] = None,
        asset_class: Optional[str] = None,
        chain: Optional[Union[str, int]] = None,
        symbols: Optional[SymbolsLike] = None,
        limit: Optional[int] = None,
    ) -> models.DailyBoard:
        """Async version of :meth:`SquidlorClient.daily_board`."""
        params = {
            "day": _format_day(day) if day is not None else None,
            "class": asset_class,
            "chain": str(chain) if chain is not None else None,
            "symbols": _symbols(symbols) if symbols else None,
            "limit": limit,
        }
        return models.DailyBoard.from_dict(await self._get_json("/v1/daily", params))

    async def daily_series(
        self,
        symbol: str,
        *,
        asset_class: Optional[str] = None,
        chain: Optional[Union[str, int]] = None,
        from_: Optional[DayLike] = None,
        to: Optional[DayLike] = None,
        limit: Optional[int] = None,
    ) -> models.DailySeries:
        """Async version of :meth:`SquidlorClient.daily_series`."""
        params = {
            "class": asset_class,
            "chain": str(chain) if chain is not None else None,
            "from": _format_day(from_) if from_ is not None else None,
            "to": _format_day(to) if to is not None else None,
            "limit": limit,
        }
        return models.DailySeries.from_dict(
            await self._get_json(f"/v1/daily/{_pair(symbol)}", params)
        )

    async def daily_price(
        self,
        symbol: str,
        day: DayLike,
        *,
        asset_class: Optional[str] = None,
        chain: Optional[Union[str, int]] = None,
    ) -> models.DailySnapshot:
        """Async version of :meth:`SquidlorClient.daily_price`."""
        params = {
            "class": asset_class,
            "chain": str(chain) if chain is not None else None,
        }
        return models.DailySnapshot.from_dict(
            await self._get_json(
                f"/v1/daily/{_pair(symbol)}/{_format_day(day)}", params
            )
        )

    # -- legacy -------------------------------------------------------------------------

    async def list_feeds_legacy(self, chain_id: Optional[int] = None) -> models.FeedList:
        """Async version of :meth:`SquidlorClient.list_feeds_legacy`."""
        return models.FeedList.from_dict(
            await self._get_json("/v1/feeds", {"chainId": chain_id})
        )

    async def get_feed_legacy(
        self, pair: str, chain_id: Optional[int] = None
    ) -> models.FeedDetail:
        """Async version of :meth:`SquidlorClient.get_feed_legacy`."""
        return models.FeedDetail.from_dict(
            await self._get_json(f"/v1/feeds/{_pair(pair)}", {"chainId": chain_id})
        )

    async def get_value_legacy(
        self, pair: str, chain_id: Optional[int] = None
    ) -> models.FeedValue:
        """Async version of :meth:`SquidlorClient.get_value_legacy`."""
        return models.FeedValue.from_dict(
            await self._get_json(f"/v1/feeds/{_pair(pair)}/value", {"chainId": chain_id})
        )

    async def get_randomness_legacy(
        self, chain_id: Optional[int] = None, *, limit: Optional[int] = None
    ) -> models.Randomness:
        """Async version of :meth:`SquidlorClient.get_randomness_legacy`."""
        return models.Randomness.from_dict(
            await self._get_json(
                "/v1/randomness", {"chainId": chain_id, "limit": limit}
            )
        )

    async def list_events_legacy(
        self, chain_id: Optional[int] = None
    ) -> models.EventsList:
        """Async version of :meth:`SquidlorClient.list_events_legacy`."""
        return models.EventsList.from_dict(
            await self._get_json("/v1/events", {"chainId": chain_id})
        )

    async def get_event_legacy(
        self, event_id: str, chain_id: Optional[int] = None
    ) -> models.Event:
        """Async version of :meth:`SquidlorClient.get_event_legacy`."""
        return models.Event.from_dict(
            await self._get_json(f"/v1/events/{event_id}", {"chainId": chain_id})
        )


__all__ = [
    "DEFAULT_BASE_URL",
    "DEFAULT_CHAIN",
    "AsyncSquidlorClient",
    "ResponseInfo",
    "SquidlorClient",
]
