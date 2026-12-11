"""Shared pacing for bulk loaders (OCP, portals, GovSpend, …).

Pacing slows requests so we avoid rate limits / lockouts. It is **not** a row
cap: full uncapped loads remain the product default. Operators may override
via Settings / env (``LOADER_*``) or CLI flags where exposed.

Default posture (documented for operators)
------------------------------------------
| Setting | Env | Default | Role |
| --- | --- | ---: | --- |
| request_delay_s | LOADER_REQUEST_DELAY_S | 0.25 | Min gap between request starts (RateGate) |
| publication_delay_s | LOADER_PUBLICATION_DELAY_S | 0.5 | Gap between OCP pub / portal starts |
| backoff_base_s | LOADER_BACKOFF_BASE_S | 2.0 | First retry wait on 429/5xx/transport |
| backoff_max_s | LOADER_BACKOFF_MAX_S | 60.0 | Cap for exponential backoff |
| max_retries | LOADER_MAX_RETRIES | 4 | Attempts per request (including first) |
| concurrency | LOADER_CONCURRENCY | 6 | Parallel workers; RateGate still paces |

Defaults target ≤30 min wall-clock for ~5k GovSpend pages without capping rows.
Jitter (±15%) is applied so concurrent workers do not sync-thump a host.
"""

from __future__ import annotations

import logging
import random
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

logger = logging.getLogger(__name__)

DEFAULT_REQUEST_DELAY_S = 0.25
DEFAULT_BACKOFF_BASE_S = 2.0
DEFAULT_BACKOFF_MAX_S = 60.0
DEFAULT_MAX_RETRIES = 4
DEFAULT_CONCURRENCY = 6
DEFAULT_PUBLICATION_DELAY_S = 0.5
DEFAULT_JITTER_RATIO = 0.15


@dataclass(frozen=True, slots=True)
class LoaderPacing:
    """Tunable delay / backoff / concurrency for loader HTTP loops."""

    request_delay_s: float = DEFAULT_REQUEST_DELAY_S
    backoff_base_s: float = DEFAULT_BACKOFF_BASE_S
    backoff_max_s: float = DEFAULT_BACKOFF_MAX_S
    max_retries: int = DEFAULT_MAX_RETRIES
    concurrency: int = DEFAULT_CONCURRENCY
    publication_delay_s: float = DEFAULT_PUBLICATION_DELAY_S
    jitter_ratio: float = DEFAULT_JITTER_RATIO


def validate_pacing(pacing: LoaderPacing) -> LoaderPacing:
    if pacing.request_delay_s < 0:
        raise ValueError("request_delay_s must be >= 0")
    if pacing.backoff_base_s <= 0:
        raise ValueError("backoff_base_s must be > 0")
    if pacing.backoff_max_s < pacing.backoff_base_s:
        raise ValueError("backoff_max_s must be >= backoff_base_s")
    if pacing.max_retries < 1:
        raise ValueError("max_retries must be >= 1")
    if pacing.concurrency < 1:
        raise ValueError("concurrency must be >= 1")
    if pacing.publication_delay_s < 0:
        raise ValueError("publication_delay_s must be >= 0")
    if pacing.jitter_ratio < 0:
        raise ValueError("jitter_ratio must be >= 0")
    return pacing


def pacing_from_settings(settings: object | None = None) -> LoaderPacing:
    """Build pacing from ``Settings`` (or defaults when settings omit fields)."""
    if settings is None:
        return validate_pacing(LoaderPacing())
    return validate_pacing(
        LoaderPacing(
            request_delay_s=float(
                getattr(settings, "loader_request_delay_s", DEFAULT_REQUEST_DELAY_S)
            ),
            backoff_base_s=float(
                getattr(settings, "loader_backoff_base_s", DEFAULT_BACKOFF_BASE_S)
            ),
            backoff_max_s=float(getattr(settings, "loader_backoff_max_s", DEFAULT_BACKOFF_MAX_S)),
            max_retries=int(getattr(settings, "loader_max_retries", DEFAULT_MAX_RETRIES)),
            concurrency=int(getattr(settings, "loader_concurrency", DEFAULT_CONCURRENCY)),
            publication_delay_s=float(
                getattr(settings, "loader_publication_delay_s", DEFAULT_PUBLICATION_DELAY_S)
            ),
        )
    )


def _with_jitter(seconds: float, jitter_ratio: float) -> float:
    if seconds <= 0 or jitter_ratio <= 0:
        return max(0.0, seconds)
    spread = seconds * jitter_ratio
    return max(0.0, seconds + random.uniform(-spread, spread))


def pace_between_requests(
    pacing: LoaderPacing,
    *,
    sleep: Callable[[float], None] = time.sleep,
) -> None:
    """Sleep the configured inter-request delay (with light jitter)."""
    delay = _with_jitter(pacing.request_delay_s, pacing.jitter_ratio)
    if delay > 0:
        sleep(delay)


def pace_between_publications(
    pacing: LoaderPacing,
    *,
    sleep: Callable[[float], None] = time.sleep,
) -> None:
    """Sleep between heavy publication / portal units."""
    delay = _with_jitter(pacing.publication_delay_s, pacing.jitter_ratio)
    if delay > 0:
        sleep(delay)


def backoff_delay_s(pacing: LoaderPacing, attempt: int) -> float:
    """Exponential backoff for attempt index 0..n (after a failure)."""
    raw = min(pacing.backoff_max_s, pacing.backoff_base_s * (2**attempt))
    return _with_jitter(raw, pacing.jitter_ratio)


def retry_after_seconds(headers: dict[str, str] | object, *, fallback: float) -> float:
    """Read Retry-After (seconds) from response headers when present."""
    get = getattr(headers, "get", None)
    raw = get("Retry-After") if callable(get) else None
    if raw is None or str(raw).strip() == "":
        return fallback
    try:
        return max(float(raw), 0.0)
    except ValueError:
        return fallback


def sleep_backoff(
    pacing: LoaderPacing,
    attempt: int,
    *,
    reason: str = "",
    sleep: Callable[[float], None] = time.sleep,
    retry_after_s: float | None = None,
) -> None:
    delay = backoff_delay_s(pacing, attempt)
    if retry_after_s is not None:
        delay = max(delay, float(retry_after_s))
    # Cap even when Retry-After is huge so a hostile header cannot stall forever.
    delay = min(delay, pacing.backoff_max_s)
    if reason:
        logger.info("loader backoff attempt=%s delay=%.2fs reason=%s", attempt, delay, reason)
    else:
        logger.info("loader backoff attempt=%s delay=%.2fs", attempt, delay)
    if delay > 0:
        sleep(delay)


def should_retry_status(status_code: int) -> bool:
    return status_code == 429 or status_code >= 500


class RateGate:
    """Global minimum gap between request *starts* (thread-safe).

    Concurrency overlaps fetch/DB work; the gate keeps origin QPS polite so
    wall-clock ≈ pages × request_delay_s rather than pages × (delay + latency).
    """

    def __init__(
        self,
        min_interval_s: float,
        *,
        sleep: Callable[[float], None] = time.sleep,
        jitter_ratio: float = DEFAULT_JITTER_RATIO,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if min_interval_s < 0:
            raise ValueError("min_interval_s must be >= 0")
        self._min_interval_s = min_interval_s
        self._sleep = sleep
        self._jitter_ratio = jitter_ratio
        self._clock = clock
        self._lock = threading.Lock()
        self._next_start = 0.0

    def wait(self) -> None:
        with self._lock:
            now = self._clock()
            wait_s = max(0.0, self._next_start - now)
            interval = _with_jitter(self._min_interval_s, self._jitter_ratio)
            self._next_start = max(now, self._next_start) + interval
        if wait_s > 0:
            self._sleep(wait_s)
