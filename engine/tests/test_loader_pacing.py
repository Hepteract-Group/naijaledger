"""Unit tests for shared loader pacing helpers."""

from naijaledger.finance.loader_pacing import (
    LoaderPacing,
    backoff_delay_s,
    pace_between_requests,
    pacing_from_settings,
    should_retry_status,
    validate_pacing,
)


def test_validate_pacing_defaults() -> None:
    pacing = validate_pacing(LoaderPacing())
    assert pacing.request_delay_s == 0.35
    assert pacing.concurrency == 1
    assert pacing.max_retries == 4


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
