"""Exceptions raised by the Squidlor client.

The error model mirrors the API's own error bodies and the behaviour of the
official TypeScript SDK: every HTTP failure raises :class:`SquidlorApiError`
carrying ``status``, ``code`` and ``retry_after_sec`` where the API provides
them.
"""

from __future__ import annotations

from typing import Optional


class SquidlorError(Exception):
    """Base class for every error raised by this client."""


class SquidlorTransportError(SquidlorError):
    """The request never produced an HTTP response (DNS, connect, timeout...).

    The underlying ``httpx`` exception is available as ``original`` and as
    ``__cause__``.
    """

    def __init__(self, message: str, *, original: Optional[BaseException] = None) -> None:
        super().__init__(message)
        self.original = original


class SquidlorApiError(SquidlorError):
    """The API answered with a non-2xx status.

    Attributes:
        status: HTTP status code (e.g. ``404``).
        code: Stable machine-readable error code when the API sent one
            (e.g. ``"RATE_LIMITED"``, ``"INVALID_API_KEY"``), else ``None``.
            Many route-guard errors carry only a human-readable ``message``;
            switch on ``status``, not on the message text.
        message: Human-readable explanation from the API.
        retry_after_sec: Seconds to wait before retrying, from the
            ``retryAfterSec`` body field or the ``Retry-After`` header.
        tier: The plan the request was billed against (``X-Squidlor-Tier``),
            when the header was present.
    """

    def __init__(
        self,
        message: str,
        *,
        status: Optional[int] = None,
        code: Optional[str] = None,
        retry_after_sec: Optional[int] = None,
        tier: Optional[str] = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status = status
        self.code = code
        self.retry_after_sec = retry_after_sec
        self.tier = tier

    def __repr__(self) -> str:  # pragma: no cover - cosmetic
        return (
            f"{type(self).__name__}(status={self.status!r}, code={self.code!r}, "
            f"message={self.message!r})"
        )


class AuthenticationError(SquidlorApiError):
    """``401 INVALID_API_KEY`` — a key was presented but is invalid/revoked.

    Retrying without the key falls back to anonymous limits.
    """


class NotFoundError(SquidlorApiError):
    """``404`` — feed, event, provider or chain not configured on this instance.

    Per the API docs this is a configuration fact, not a transient failure:
    retrying will not change the answer.
    """


class RateLimitError(SquidlorApiError):
    """``429 RATE_LIMITED`` — wait ``retry_after_sec`` seconds before retrying."""


class ServiceUnavailableError(SquidlorApiError):
    """``503`` — the aggregate could not be read, or a store (history, daily,
    realtime) is not enabled/reachable on this deployment.

    On a ``/value`` read this means the feed exists but has no usable answer
    right now (its ``peek()`` reverted, usually too few healthy sources). It
    is transient and worth retrying with backoff — and worth alerting on,
    because it means the feed is degraded.
    """
