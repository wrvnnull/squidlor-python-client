"""Typed response models for the Squidlor Aggregator API.

Models are plain dataclasses parsed from the API's JSON with
``Model.from_dict(...)``. Prices that the API returns as decimal strings are
exposed as :class:`decimal.Decimal` so no precision is lost; the raw integer
forms (``priceRaw`` / ``valueRaw`` / ``medianRaw``) are kept as strings, since
they can exceed IEEE-754 precision.

Field names are snake_case versions of the API's camelCase JSON keys.
Unknown keys in a response are ignored, so the client keeps working when the
API adds fields. The two least-specified responses (point-in-time reads and
proofs) additionally keep the full payload in ``raw``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional


def _dec(value: Any) -> Optional[Decimal]:
    """Parse a decimal string/number into Decimal, tolerating absence."""
    if value is None:
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def _int(value: Any) -> Optional[int]:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


# --------------------------------------------------------------------------
# Meta
# --------------------------------------------------------------------------


@dataclass
class ServiceInfo:
    """``GET /`` — service discovery document."""

    name: Optional[str] = None
    version: Optional[str] = None
    endpoints: Dict[str, str] = field(default_factory=dict)
    chains: List[str] = field(default_factory=list)
    auth: Dict[str, Any] = field(default_factory=dict)
    openapi: Optional[str] = None

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ServiceInfo":
        return cls(
            name=data.get("name"),
            version=data.get("version"),
            endpoints=dict(data.get("endpoints") or {}),
            chains=list(data.get("chains") or []),
            auth=dict(data.get("auth") or {}),
            openapi=data.get("openapi"),
        )


@dataclass
class Health:
    """``GET /health`` — flat liveness probe."""

    status: Optional[str] = None
    service: Optional[str] = None
    env: Optional[str] = None

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Health":
        return cls(status=data.get("status"), service=data.get("service"), env=data.get("env"))


@dataclass
class MeteringHealth:
    """``GET /health/metering`` — metering subsystem diagnostics."""

    status: Optional[str] = None
    configured: Dict[str, Any] = field(default_factory=dict)
    key_cache: Dict[str, Any] = field(default_factory=dict)
    rate_limiter: Dict[str, Any] = field(default_factory=dict)
    usage: Dict[str, Any] = field(default_factory=dict)
    mongo: Optional[str] = None

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "MeteringHealth":
        return cls(
            status=data.get("status"),
            configured=dict(data.get("configured") or {}),
            key_cache=dict(data.get("keyCache") or {}),
            rate_limiter=dict(data.get("rateLimiter") or {}),
            usage=dict(data.get("usage") or {}),
            mongo=data.get("mongo"),
        )


# --------------------------------------------------------------------------
# Feeds
# --------------------------------------------------------------------------


@dataclass
class FeedSummary:
    """One feed in ``GET /v1/{chain}/feeds``."""

    chain_id: Optional[int] = None
    pair: Optional[str] = None
    aggregator: Optional[str] = None
    description: Optional[str] = None
    kind: Optional[str] = None
    median: Optional[Decimal] = None
    healthy_count: Optional[int] = None
    total_sources: Optional[int] = None
    freshest_updated_at: Optional[int] = None
    peek_error: Optional[str] = None

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "FeedSummary":
        return cls(
            chain_id=_int(data.get("chainId")),
            pair=data.get("pair"),
            aggregator=data.get("aggregator"),
            description=data.get("description"),
            kind=data.get("kind"),
            median=_dec(data.get("median")),
            healthy_count=_int(data.get("healthyCount")),
            total_sources=_int(data.get("totalSources")),
            freshest_updated_at=_int(data.get("freshestUpdatedAt")),
            peek_error=data.get("peekError"),
        )


@dataclass
class FeedList:
    """``GET /v1/{chain}/feeds`` response."""

    chain_id: Optional[int] = None
    count: int = 0
    feeds: List[FeedSummary] = field(default_factory=list)
    cached_at: Optional[str] = None

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "FeedList":
        return cls(
            chain_id=_int(data.get("chainId")),
            count=_int(data.get("count")) or 0,
            feeds=[FeedSummary.from_dict(f) for f in data.get("feeds") or []],
            cached_at=data.get("cachedAt"),
        )


@dataclass
class SourceEntry:
    """One source adapter behind an aggregator (live read)."""

    index: Optional[int] = None
    adapter: Optional[str] = None
    name: Optional[str] = None
    enabled: Optional[bool] = None
    max_staleness: Optional[int] = None
    price: Optional[Decimal] = None
    price_raw: Optional[str] = None
    updated_at: Optional[int] = None
    is_stale: Optional[bool] = None
    error: Optional[str] = None

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "SourceEntry":
        return cls(
            index=_int(data.get("index")),
            adapter=data.get("adapter"),
            name=data.get("name"),
            enabled=data.get("enabled"),
            max_staleness=_int(data.get("maxStaleness")),
            price=_dec(data.get("price")),
            price_raw=data.get("priceRaw"),
            updated_at=_int(data.get("updatedAt")),
            is_stale=data.get("isStale"),
            error=data.get("error"),
        )


@dataclass
class FeedDetail:
    """``GET /v1/{chain}/feeds/{pair}`` — full aggregator state."""

    chain_id: Optional[int] = None
    pair: Optional[str] = None
    aggregator: Optional[str] = None
    description: Optional[str] = None
    decimals: Optional[int] = None
    owner: Optional[str] = None
    selection_mode: Optional[str] = None
    min_healthy_sources: Optional[int] = None
    default_max_staleness: Optional[int] = None
    latest_round_id: Optional[str] = None
    median: Optional[Decimal] = None
    median_raw: Optional[str] = None
    freshest_updated_at: Optional[int] = None
    healthy_count: Optional[int] = None
    peek_error: Optional[str] = None
    sources: List[SourceEntry] = field(default_factory=list)
    cached_at: Optional[str] = None

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "FeedDetail":
        return cls(
            chain_id=_int(data.get("chainId")),
            pair=data.get("pair"),
            aggregator=data.get("aggregator"),
            description=data.get("description"),
            decimals=_int(data.get("decimals")),
            owner=data.get("owner"),
            selection_mode=data.get("selectionMode"),
            min_healthy_sources=_int(data.get("minHealthySources")),
            default_max_staleness=_int(data.get("defaultMaxStaleness")),
            latest_round_id=data.get("latestRoundId"),
            median=_dec(data.get("median")),
            median_raw=data.get("medianRaw"),
            freshest_updated_at=_int(data.get("freshestUpdatedAt")),
            healthy_count=_int(data.get("healthyCount")),
            peek_error=data.get("peekError"),
            sources=[SourceEntry.from_dict(s) for s in data.get("sources") or []],
            cached_at=data.get("cachedAt"),
        )


@dataclass
class FeedValue:
    """``GET /v1/{chain}/feeds/{pair}/value`` — just the number.

    Also used for the legacy ``/v1/feeds/{pair}/value`` response, which adds
    ``ok``, ``total_sources`` and ``mode``.
    """

    pair: Optional[str] = None
    chain_id: Optional[int] = None
    value: Optional[Decimal] = None
    value_raw: Optional[str] = None
    decimals: Optional[int] = None
    healthy_count: Optional[int] = None
    updated_at: Optional[int] = None
    ok: Optional[bool] = None
    total_sources: Optional[int] = None
    mode: Optional[str] = None

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "FeedValue":
        return cls(
            pair=data.get("pair"),
            chain_id=_int(data.get("chainId")),
            value=_dec(data.get("value")),
            value_raw=data.get("valueRaw"),
            decimals=_int(data.get("decimals")),
            healthy_count=_int(data.get("healthyCount")),
            updated_at=_int(data.get("updatedAt")),
            ok=data.get("ok"),
            total_sources=_int(data.get("totalSources")),
            mode=data.get("mode"),
        )


@dataclass
class Constituent:
    """One off-chain quote provider's answer in a constituents response."""

    name: Optional[str] = None
    price: Optional[float] = None
    error: Optional[str] = None

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Constituent":
        price = data.get("price")
        return cls(
            name=data.get("name"),
            price=float(price) if price is not None else None,
            error=data.get("error"),
        )


@dataclass
class OnChainLeg:
    """The stored ``squidlor:`` leg of an equity feed."""

    price: Optional[Decimal] = None
    updated_at: Optional[int] = None
    age_hours: Optional[float] = None
    is_stale: Optional[bool] = None

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "OnChainLeg":
        age = data.get("ageHours")
        return cls(
            price=_dec(data.get("price")),
            updated_at=_int(data.get("updatedAt")),
            age_hours=float(age) if age is not None else None,
            is_stale=data.get("isStale"),
        )


@dataclass
class Constituents:
    """``GET /v1/{chain}/feeds/{pair}/constituents`` (USD equity pairs only).

    ``live_off_chain_median`` is what Squidlor *would* publish right now. It
    is NOT the on-chain value and must never be substituted for it — the API
    repeats this in the ``warning`` field of every response.
    """

    chain_id: Optional[int] = None
    pair: Optional[str] = None
    on_chain_squidlor: Optional[OnChainLeg] = None
    symbol: Optional[str] = None
    live_off_chain_median: Optional[float] = None
    contributors: List[str] = field(default_factory=list)
    sources: List[Constituent] = field(default_factory=list)
    warning: Optional[str] = None
    as_of: Optional[str] = None

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Constituents":
        leg = data.get("onChainSquidlor")
        median = data.get("liveOffChainMedian")
        return cls(
            chain_id=_int(data.get("chainId")),
            pair=data.get("pair"),
            on_chain_squidlor=OnChainLeg.from_dict(leg) if isinstance(leg, dict) else None,
            symbol=data.get("symbol"),
            live_off_chain_median=float(median) if median is not None else None,
            contributors=list(data.get("contributors") or []),
            sources=[Constituent.from_dict(s) for s in data.get("sources") or []],
            warning=data.get("warning"),
            as_of=data.get("asOf"),
        )


# --------------------------------------------------------------------------
# History / OHLC / audit
# --------------------------------------------------------------------------


@dataclass
class HistoryPoint:
    """One recorded median sample."""

    ts: Optional[str] = None
    bucket: Optional[str] = None
    median: Optional[Decimal] = None
    median_num: Optional[float] = None
    healthy_count: Optional[int] = None

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "HistoryPoint":
        num = data.get("medianNum")
        return cls(
            ts=data.get("ts"),
            bucket=data.get("bucket"),
            median=_dec(data.get("median")),
            median_num=float(num) if num is not None else None,
            healthy_count=_int(data.get("healthyCount")),
        )


@dataclass
class History:
    """``GET /v1/{chain}/feeds/{pair}/history`` — oldest-first."""

    chain_id: Optional[int] = None
    pair: Optional[str] = None
    interval: Optional[str] = None
    count: int = 0
    points: List[HistoryPoint] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "History":
        return cls(
            chain_id=_int(data.get("chainId")),
            pair=data.get("pair"),
            interval=data.get("interval"),
            count=_int(data.get("count")) or 0,
            points=[HistoryPoint.from_dict(p) for p in data.get("points") or []],
        )


@dataclass
class OhlcCandle:
    t: Optional[str] = None
    open: Optional[float] = None
    high: Optional[float] = None
    low: Optional[float] = None
    close: Optional[float] = None
    samples: Optional[int] = None

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "OhlcCandle":
        def _f(key: str) -> Optional[float]:
            v = data.get(key)
            return float(v) if v is not None else None

        return cls(
            t=data.get("t"),
            open=_f("open"),
            high=_f("high"),
            low=_f("low"),
            close=_f("close"),
            samples=_int(data.get("samples")),
        )


@dataclass
class Ohlc:
    """``GET /v1/{chain}/feeds/{pair}/ohlc`` — oldest-first."""

    chain_id: Optional[int] = None
    pair: Optional[str] = None
    interval: Optional[str] = None
    count: int = 0
    candles: List[OhlcCandle] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Ohlc":
        return cls(
            chain_id=_int(data.get("chainId")),
            pair=data.get("pair"),
            interval=data.get("interval"),
            count=_int(data.get("count")) or 0,
            candles=[OhlcCandle.from_dict(c) for c in data.get("candles") or []],
        )


@dataclass
class SourceSample:
    """One source's answer within a recorded round."""

    index: Optional[int] = None
    adapter: Optional[str] = None
    name: Optional[str] = None
    enabled: Optional[bool] = None
    price: Optional[Decimal] = None
    price_num: Optional[float] = None
    updated_at: Optional[int] = None
    is_stale: Optional[bool] = None
    deviation_bps: Optional[float] = None
    error: Optional[str] = None

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "SourceSample":
        num = data.get("priceNum")
        dev = data.get("deviationBps")
        return cls(
            index=_int(data.get("index")),
            adapter=data.get("adapter"),
            name=data.get("name"),
            enabled=data.get("enabled"),
            price=_dec(data.get("price")),
            price_num=float(num) if num is not None else None,
            updated_at=_int(data.get("updatedAt")),
            is_stale=data.get("isStale"),
            deviation_bps=float(dev) if dev is not None else None,
            error=data.get("error"),
        )


@dataclass
class AuditRound:
    """One recorded round of one feed — the audit unit."""

    chain_id: Optional[int] = None
    pair: Optional[str] = None
    ts: Optional[str] = None
    decimals: Optional[int] = None
    selection_mode: Optional[str] = None
    median: Optional[Decimal] = None
    median_num: Optional[float] = None
    median_raw: Optional[str] = None
    healthy_count: Optional[int] = None
    freshest_updated_at: Optional[int] = None
    peek_error: Optional[str] = None
    max_abs_deviation_bps: Optional[float] = None
    flagged: bool = False
    flag_reasons: List[str] = field(default_factory=list)
    sources: List[SourceSample] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "AuditRound":
        num = data.get("medianNum")
        dev = data.get("maxAbsDeviationBps")
        return cls(
            chain_id=_int(data.get("chainId")),
            pair=data.get("pair"),
            ts=data.get("ts"),
            decimals=_int(data.get("decimals")),
            selection_mode=data.get("selectionMode"),
            median=_dec(data.get("median")),
            median_num=float(num) if num is not None else None,
            median_raw=data.get("medianRaw"),
            healthy_count=_int(data.get("healthyCount")),
            freshest_updated_at=_int(data.get("freshestUpdatedAt")),
            peek_error=data.get("peekError"),
            max_abs_deviation_bps=float(dev) if dev is not None else None,
            flagged=bool(data.get("flagged", False)),
            flag_reasons=list(data.get("flagReasons") or []),
            sources=[SourceSample.from_dict(s) for s in data.get("sources") or []],
        )


@dataclass
class AuditTrail:
    """``GET /v1/{chain}/feeds/{pair}/audit`` — newest-first."""

    chain_id: Optional[int] = None
    pair: Optional[str] = None
    count: int = 0
    rounds: List[AuditRound] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "AuditTrail":
        return cls(
            chain_id=_int(data.get("chainId")),
            pair=data.get("pair"),
            count=_int(data.get("count")) or 0,
            rounds=[AuditRound.from_dict(r) for r in data.get("rounds") or []],
        )


# --------------------------------------------------------------------------
# Point-in-time reads, proofs, provider scorecards
# --------------------------------------------------------------------------


@dataclass
class PointInTime:
    """``GET /v1/{chain}/feeds/{pair}/at`` — nearest recorded observation.

    The observation itself is a recorded round (same shape as an audit
    round). ``offset_seconds`` is negative when the observation precedes the
    requested moment. ``raw`` keeps the full payload.
    """

    chain_id: Optional[int] = None
    pair: Optional[str] = None
    requested_at: Optional[str] = None
    offset_seconds: Optional[float] = None
    observation: Optional[AuditRound] = None
    raw: Dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "PointInTime":
        obs = data.get("observation")
        if not isinstance(obs, dict) and data.get("ts") is not None:
            obs = data  # the round may be inlined at the top level
        offset = data.get("offsetSeconds")
        return cls(
            chain_id=_int(data.get("chainId")),
            pair=data.get("pair"),
            requested_at=data.get("requestedAt") or data.get("requested"),
            offset_seconds=float(offset) if offset is not None else None,
            observation=AuditRound.from_dict(obs) if isinstance(obs, dict) else None,
            raw=dict(data),
        )


@dataclass
class Proof:
    """``GET /v1/{chain}/feeds/{pair}/at/proof`` — observation + Merkle proof.

    A successful response carries ``root``, ``leaf``, ``proof`` and the
    anchor transaction, so a verifier can recompute the leaf from the
    observation fields and check inclusion without trusting the API.
    ``raw`` keeps the full payload.
    """

    observation: Optional[PointInTime] = None
    root: Optional[str] = None
    leaf: Optional[str] = None
    proof: List[str] = field(default_factory=list)
    anchor_tx: Optional[str] = None
    raw: Dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Proof":
        anchor = data.get("anchor") if isinstance(data.get("anchor"), dict) else {}
        return cls(
            observation=PointInTime.from_dict(data),
            root=data.get("root"),
            leaf=data.get("leaf"),
            proof=list(data.get("proof") or []),
            anchor_tx=data.get("anchorTx") or data.get("txHash") or anchor.get("txHash"),
            raw=dict(data),
        )


@dataclass
class ProviderScorecard:
    """One provider's scorecard over a window (see the providers docs page).

    ``fresh_rate`` is the share of sampled rounds in which the source was
    inside its staleness window — the closest thing here to uptime.
    ``deviation`` holds median / p95 / max distance from the round median in
    basis points; ``worst`` is the single worst round. ``raw`` keeps any
    fields this model does not name.
    """

    name: Optional[str] = None
    provider: Optional[str] = None
    kind: Optional[str] = None
    rounds: Optional[int] = None
    fresh_rate: Optional[float] = None
    stale_rate: Optional[float] = None
    error_rate: Optional[float] = None
    outlier_rate: Optional[float] = None
    deviation: Dict[str, Any] = field(default_factory=dict)
    worst: Optional[Dict[str, Any]] = None
    raw: Dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ProviderScorecard":
        def _f(key: str) -> Optional[float]:
            v = data.get(key)
            return float(v) if v is not None else None

        worst = data.get("worst")
        return cls(
            name=data.get("name") or data.get("source"),
            provider=data.get("provider"),
            kind=data.get("kind"),
            rounds=_int(data.get("rounds") or data.get("samples")),
            fresh_rate=_f("freshRate"),
            stale_rate=_f("staleRate"),
            error_rate=_f("errorRate"),
            outlier_rate=_f("outlierRate"),
            deviation=dict(data.get("deviation") or {}),
            worst=dict(worst) if isinstance(worst, dict) else None,
            raw=dict(data),
        )


@dataclass
class ProviderScorecards:
    """``GET /v1/{chain}/providers`` — every source on a chain, graded."""

    chain_id: Optional[int] = None
    providers: List[ProviderScorecard] = field(default_factory=list)
    summary: Dict[str, Any] = field(default_factory=dict)
    raw: Dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ProviderScorecards":
        items = data.get("providers") or data.get("scorecards") or data.get("sources") or []
        return cls(
            chain_id=_int(data.get("chainId")),
            providers=[ProviderScorecard.from_dict(p) for p in items],
            summary=dict(data.get("summary") or {}),
            raw=dict(data),
        )


# --------------------------------------------------------------------------
# Randomness & events
# --------------------------------------------------------------------------


@dataclass
class RandomnessRequest:
    sequence_number: Optional[str] = None
    requester: Optional[str] = None
    randomness: Optional[str] = None
    randomness_decimal: Optional[str] = None
    requested_at: Optional[int] = None
    fulfilled_at: Optional[int] = None
    fulfilled: bool = False

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "RandomnessRequest":
        return cls(
            sequence_number=data.get("sequenceNumber"),
            requester=data.get("requester"),
            randomness=data.get("randomness"),
            randomness_decimal=data.get("randomnessDecimal"),
            requested_at=_int(data.get("requestedAt")),
            fulfilled_at=_int(data.get("fulfilledAt")),
            fulfilled=bool(data.get("fulfilled", False)),
        )


@dataclass
class Randomness:
    """``GET /v1/{chain}/randomness`` — randomness contract state."""

    chain_id: Optional[int] = None
    contract: Optional[str] = None
    entropy: Optional[str] = None
    provider: Optional[str] = None
    owner: Optional[str] = None
    fee_wei: Optional[str] = None
    fee_eth: Optional[str] = None
    total_requests: Optional[str] = None
    recent_requests: List[RandomnessRequest] = field(default_factory=list)
    cached_at: Optional[str] = None

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Randomness":
        return cls(
            chain_id=_int(data.get("chainId")),
            contract=data.get("contract"),
            entropy=data.get("entropy"),
            provider=data.get("provider"),
            owner=data.get("owner"),
            fee_wei=data.get("feeWei"),
            fee_eth=data.get("feeEth"),
            total_requests=data.get("totalRequests"),
            recent_requests=[
                RandomnessRequest.from_dict(r) for r in data.get("recentRequests") or []
            ],
            cached_at=data.get("cachedAt"),
        )


@dataclass
class AggregatedOutcome:
    outcome: Optional[str] = None
    outcome_code: Optional[int] = None
    resolved_count: Optional[int] = None
    total_enabled: Optional[int] = None
    error: Optional[str] = None

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "AggregatedOutcome":
        return cls(
            outcome=data.get("outcome"),
            outcome_code=_int(data.get("outcomeCode")),
            resolved_count=_int(data.get("resolvedCount")),
            total_enabled=_int(data.get("totalEnabled")),
            error=data.get("error"),
        )


@dataclass
class PerSourceOutcome:
    source_index: Optional[int] = None
    source_name: Optional[str] = None
    outcome: Optional[str] = None
    outcome_code: Optional[int] = None
    resolved: bool = False
    resolved_at: Optional[int] = None
    enabled: Optional[bool] = None
    adapter: Optional[str] = None

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "PerSourceOutcome":
        return cls(
            source_index=_int(data.get("sourceIndex")),
            source_name=data.get("sourceName"),
            outcome=data.get("outcome"),
            outcome_code=_int(data.get("outcomeCode")),
            resolved=bool(data.get("resolved", False)),
            resolved_at=_int(data.get("resolvedAt")),
            enabled=data.get("enabled"),
            adapter=data.get("adapter"),
        )


@dataclass
class Event:
    """One registered event-outcome question."""

    event_id: Optional[str] = None
    chain_id: Optional[int] = None
    question: Optional[str] = None
    registered_at: Optional[int] = None
    liveness_seconds: Optional[int] = None
    aggregated: Optional[AggregatedOutcome] = None
    per_source: List[PerSourceOutcome] = field(default_factory=list)
    cached_at: Optional[str] = None

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Event":
        agg = data.get("aggregated")
        return cls(
            event_id=data.get("eventId"),
            chain_id=_int(data.get("chainId")),
            question=data.get("question"),
            registered_at=_int(data.get("registeredAt")),
            liveness_seconds=_int(data.get("livenessSeconds")),
            aggregated=AggregatedOutcome.from_dict(agg) if isinstance(agg, dict) else None,
            per_source=[PerSourceOutcome.from_dict(s) for s in data.get("perSource") or []],
            cached_at=data.get("cachedAt"),
        )


@dataclass
class EventsList:
    """``GET /v1/{chain}/events`` — aggregator config plus all events."""

    chain_id: Optional[int] = None
    aggregator: Optional[str] = None
    resolver: Optional[str] = None
    mode: Optional[str] = None
    min_healthy: Optional[int] = None
    source_count: Optional[int] = None
    events: List[Event] = field(default_factory=list)
    cached_at: Optional[str] = None

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "EventsList":
        return cls(
            chain_id=_int(data.get("chainId")),
            aggregator=data.get("aggregator"),
            resolver=data.get("resolver"),
            mode=data.get("mode"),
            min_healthy=_int(data.get("minHealthy")),
            source_count=_int(data.get("sourceCount")),
            events=[Event.from_dict(e) for e in data.get("events") or []],
            cached_at=data.get("cachedAt"),
        )


# --------------------------------------------------------------------------
# Realtime prices (off-chain)
# --------------------------------------------------------------------------


@dataclass
class PriceTick:
    """One realtime off-chain median (1s cadence).

    This is NOT the value a contract reads; use the feeds endpoints for
    anything that must agree with on-chain state.
    """

    symbol: Optional[str] = None
    price: Optional[float] = None
    price_raw: Optional[str] = None
    decimals: Optional[int] = None
    ts: Optional[int] = None
    seq: Optional[int] = None
    venues: Dict[str, float] = field(default_factory=dict)
    freshest_age_ms: Optional[int] = None
    age_ms: Optional[int] = None
    stale: Optional[bool] = None
    engine_age_ms: Optional[int] = None
    as_of: Optional[str] = None

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "PriceTick":
        price = data.get("price")
        venues = data.get("venues") or {}
        return cls(
            symbol=data.get("symbol"),
            price=float(price) if price is not None else None,
            price_raw=data.get("priceRaw"),
            decimals=_int(data.get("decimals")),
            ts=_int(data.get("ts")),
            seq=_int(data.get("seq")),
            venues={k: float(v) for k, v in venues.items() if v is not None},
            freshest_age_ms=_int(data.get("freshestAgeMs")),
            age_ms=_int(data.get("ageMs")),
            stale=data.get("stale"),
            engine_age_ms=_int(data.get("engineAgeMs")),
            as_of=data.get("asOf"),
        )


@dataclass
class PriceList:
    """``GET /v1/prices`` — latest realtime median for every symbol."""

    count: int = 0
    engine_age_ms: Optional[int] = None
    prices: List[PriceTick] = field(default_factory=list)
    note: Optional[str] = None
    as_of: Optional[str] = None

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "PriceList":
        return cls(
            count=_int(data.get("count")) or 0,
            engine_age_ms=_int(data.get("engineAgeMs")),
            prices=[PriceTick.from_dict(p) for p in data.get("prices") or []],
            note=data.get("note"),
            as_of=data.get("asOf"),
        )


@dataclass
class StreamMessage:
    """One Server-Sent Events frame from ``GET /v1/prices/stream``.

    ``data`` is a :class:`PriceTick` for ``tick`` frames, a :class:`PriceList`
    for the initial ``snapshot`` frame, and a plain dict for ``event`` frames
    (``deviation`` / ``stale`` / ``recovered``).
    """

    event: str
    data: Any = None


# --------------------------------------------------------------------------
# Daily price book
# --------------------------------------------------------------------------


@dataclass
class DailyPrice:
    """One asset's price at one 00:00 UTC boundary, from the permanent book.

    Read ``source`` before trusting a row for settlement: ``price-stream``
    and ``equity-median`` are live captures, ``onchain:`` rows come from the
    aggregator, ``backfill:`` rows are external daily candles seeded for days
    that predate the service.
    """

    asset_class: Optional[str] = None
    symbol: Optional[str] = None
    quote: Optional[str] = None
    day: Optional[str] = None
    at: Optional[str] = None
    observed_at: Optional[str] = None
    offset_ms: Optional[int] = None
    price: Optional[float] = None
    price_raw: Optional[str] = None
    decimals: Optional[int] = None
    source: Optional[str] = None
    contributors: List[str] = field(default_factory=list)
    contributor_count: Optional[int] = None
    chain_id: Optional[int] = None
    stale: Optional[bool] = None
    session: Optional[str] = None
    session_inferred: Optional[bool] = None
    note: Optional[str] = None

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "DailyPrice":
        price = data.get("price")
        return cls(
            asset_class=data.get("assetClass"),
            symbol=data.get("symbol"),
            quote=data.get("quote"),
            day=data.get("day"),
            at=data.get("at"),
            observed_at=data.get("observedAt"),
            offset_ms=_int(data.get("offsetMs")),
            price=float(price) if price is not None else None,
            price_raw=data.get("priceRaw"),
            decimals=_int(data.get("decimals")),
            source=data.get("source"),
            contributors=list(data.get("contributors") or []),
            contributor_count=_int(data.get("contributorCount")),
            chain_id=_int(data.get("chainId")),
            stale=data.get("stale"),
            session=data.get("session"),
            session_inferred=data.get("sessionInferred"),
            note=data.get("note"),
        )


@dataclass
class DailyBoard:
    """``GET /v1/daily`` — every asset at one 00:00 UTC boundary."""

    day: Optional[str] = None
    at: Optional[str] = None
    count: int = 0
    prices: List[DailyPrice] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "DailyBoard":
        return cls(
            day=data.get("day"),
            at=data.get("at"),
            count=_int(data.get("count")) or 0,
            prices=[DailyPrice.from_dict(p) for p in data.get("prices") or []],
        )


@dataclass
class DailySeries:
    """``GET /v1/daily/{symbol}`` — oldest-first daily series for one asset."""

    symbol: Optional[str] = None
    asset_class: Optional[str] = None
    count: int = 0
    from_day: Optional[str] = None
    to_day: Optional[str] = None
    prices: List[DailyPrice] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "DailySeries":
        return cls(
            symbol=data.get("symbol"),
            asset_class=data.get("assetClass"),
            count=_int(data.get("count")) or 0,
            from_day=data.get("from"),
            to_day=data.get("to"),
            prices=[DailyPrice.from_dict(p) for p in data.get("prices") or []],
        )


@dataclass
class DailySnapshot:
    """``GET /v1/daily/{symbol}/{day}`` — exact day in, one price out."""

    symbol: Optional[str] = None
    day: Optional[str] = None
    at: Optional[str] = None
    price: Optional[DailyPrice] = None
    also_stored: List[DailyPrice] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "DailySnapshot":
        price = data.get("price")
        return cls(
            symbol=data.get("symbol"),
            day=data.get("day"),
            at=data.get("at"),
            price=DailyPrice.from_dict(price) if isinstance(price, dict) else None,
            also_stored=[DailyPrice.from_dict(p) for p in data.get("alsoStored") or []],
        )


@dataclass
class DailyCoverageClass:
    asset_class: Optional[str] = None
    rows: Optional[int] = None
    symbol_count: Optional[int] = None
    first_day: Optional[str] = None
    last_day: Optional[str] = None

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "DailyCoverageClass":
        return cls(
            asset_class=data.get("assetClass"),
            rows=_int(data.get("rows")),
            symbol_count=_int(data.get("symbolCount")),
            first_day=data.get("firstDay"),
            last_day=data.get("lastDay"),
        )


@dataclass
class DailyCoverage:
    """``GET /v1/daily/coverage`` — what the daily price book holds."""

    classes: List[DailyCoverageClass] = field(default_factory=list)
    recent_gaps: Dict[str, Any] = field(default_factory=dict)
    note: Optional[str] = None

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "DailyCoverage":
        return cls(
            classes=[DailyCoverageClass.from_dict(c) for c in data.get("classes") or []],
            recent_gaps=dict(data.get("recentGaps") or {}),
            note=data.get("note"),
        )
