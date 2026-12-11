"""Unit tests for shared loader pacing helpers."""

from naijaledger.finance.loader_pacing import (
    LoaderPacing,
    RateGate,
    backoff_delay_s,
    pace_between_requests,
    pacing_from_settings,
    retry_after_seconds,
    should_retry_status,
    sleep_backoff,
    validate_pacing,
)


def test_validate_pacing_defaults() -> None:
    pacing = validate_pacing(LoaderPacing())
    assert pacing.request_delay_s == 0.25
    assert pacing.concurrency == 6
    assert pacing.max_retries == 4


def test_rate_gate_spaces_starts() -> None:
    slept: list[float] = []
    clock = {"t": 0.0}

    def _clock() -> float:
        return clock["t"]

    def _sleep(seconds: float) -> None:
        slept.append(seconds)
        clock["t"] += seconds

    gate = RateGate(0.5, sleep=_sleep, jitter_ratio=0.0, clock=_clock)
    gate.wait()
    assert slept == []
    gate.wait()
    assert slept == [0.5]


def test_backoff_grows_then_caps() -> None:
    pacing = LoaderPacing(backoff_base_s=2.0, backoff_max_s=10.0, jitter_ratio=0.0)
    assert backoff_delay_s(pacing, 0) == 2.0
    assert backoff_delay_s(pacing, 1) == 4.0
    assert backoff_delay_s(pacing, 3) == 10.0


def test_pace_between_requests_uses_sleep() -> None:
    slept: list[float] = []
    pacing = LoaderPacing(request_delay_s=0.5, jitter_ratio=0.0)
    pace_between_requests(pacing, sleep=slept.append)
    assert slept == [0.5]


def test_should_retry_status() -> None:
    assert should_retry_status(429) is True
    assert should_retry_status(503) is True
    assert should_retry_status(404) is False


def test_pacing_from_settings_object() -> None:
    class _S:
        loader_request_delay_s = 0.2
        loader_backoff_base_s = 1.5
        loader_backoff_max_s = 30.0
        loader_max_retries = 3
        loader_concurrency = 2
        loader_publication_delay_s = 0.8

    pacing = pacing_from_settings(_S())
    assert pacing.request_delay_s == 0.2
    assert pacing.concurrency == 2
    assert pacing.max_retries == 3


def test_retry_after_seconds_parses_header() -> None:
    assert retry_after_seconds({"Retry-After": "12"}, fallback=1.0) == 12.0
    assert retry_after_seconds({}, fallback=3.0) == 3.0
    assert retry_after_seconds({"Retry-After": "nope"}, fallback=2.5) == 2.5


def test_sleep_backoff_honours_retry_after_floor() -> None:
    slept: list[float] = []
    pacing = LoaderPacing(backoff_base_s=1.0, backoff_max_s=60.0, jitter_ratio=0.0)
    sleep_backoff(pacing, 0, sleep=slept.append, retry_after_s=8.0)
    assert slept == [8.0]


def test_sleep_backoff_clamps_huge_retry_after() -> None:
    slept: list[float] = []
    pacing = LoaderPacing(backoff_base_s=1.0, backoff_max_s=60.0, jitter_ratio=0.0)
    sleep_backoff(pacing, 0, sleep=slept.append, retry_after_s=999_999_999.0)
    assert slept == [60.0]
