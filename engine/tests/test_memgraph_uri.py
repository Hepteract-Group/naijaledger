import pytest

from naijaledger.graph.client import (
    DEFAULT_MEMGRAPH_URL,
    ISOLATED_TEST_MEMGRAPH_URL,
    LIVE_MEMGRAPH_URL,
    effective_bolt_port,
    is_live_memgraph_url,
    memgraph_reachable,
    resolve_api_memgraph_url,
    resolve_rebuild_memgraph_url,
    resolve_test_memgraph_url,
)


def test_api_default_stays_on_live_localhost(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MEMGRAPH_URL", raising=False)
    monkeypatch.delenv("MEMGRAPH_URI", raising=False)
    assert resolve_api_memgraph_url() == LIVE_MEMGRAPH_URL
    assert DEFAULT_MEMGRAPH_URL == "bolt://localhost:7687"


def test_omitted_bolt_port_is_live_7687() -> None:
    assert effective_bolt_port("bolt://localhost") == 7687
    assert effective_bolt_port("bolt://127.0.0.1") == 7687
    assert effective_bolt_port("bolt://[::1]") == 7687
    assert is_live_memgraph_url("bolt://localhost") is True
    assert is_live_memgraph_url("bolt://127.0.0.1") is True
    assert is_live_memgraph_url("bolt://[::1]") is True


def test_test_uri_defaults_to_isolated_port(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MEMGRAPH_TEST_URI", raising=False)
    monkeypatch.setenv("MEMGRAPH_URI", "bolt://localhost:7687")
    monkeypatch.setenv("MEMGRAPH_URL", "bolt://localhost:7687")
    resolved = resolve_test_memgraph_url()
    assert resolved == ISOLATED_TEST_MEMGRAPH_URL
    assert resolved == "bolt://127.0.0.1:17687"
    assert is_live_memgraph_url(resolved) is False


@pytest.mark.parametrize(
    "live_uri",
    [
        "bolt://localhost:7687",
        "bolt://127.0.0.1:7687",
        "bolt://[::1]:7687",
        "bolt://localhost",
        "bolt://127.0.0.1",
        "bolt://[::1]",
    ],
)
def test_test_uri_rejects_live_uris(monkeypatch: pytest.MonkeyPatch, live_uri: str) -> None:
    monkeypatch.setenv("MEMGRAPH_TEST_URI", live_uri)
    with pytest.raises(ValueError, match="refuse live Memgraph URI"):
        resolve_test_memgraph_url()


def test_live_uri_matches_loopback_hosts() -> None:
    assert is_live_memgraph_url("bolt://localhost:7687") is True
    assert is_live_memgraph_url("bolt://127.0.0.1:7687") is True
    assert is_live_memgraph_url("bolt://[::1]:7687") is True
    assert is_live_memgraph_url("bolt://localhost") is True
    assert is_live_memgraph_url("bolt://127.0.0.1:17687") is False


def test_rebuild_refuses_unset_uri(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MEMGRAPH_URL", raising=False)
    monkeypatch.delenv("MEMGRAPH_URI", raising=False)
    with pytest.raises(ValueError, match="refused the live default"):
        resolve_rebuild_memgraph_url()


def test_rebuild_accepts_explicit_live_uri(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MEMGRAPH_URL", raising=False)
    monkeypatch.setenv("MEMGRAPH_URI", "bolt://localhost:7687")
    assert resolve_rebuild_memgraph_url() == "bolt://localhost:7687"


def test_rebuild_accepts_explicit_isolated_uri(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MEMGRAPH_URL", raising=False)
    monkeypatch.setenv("MEMGRAPH_URI", "bolt://127.0.0.1:17687")
    assert resolve_rebuild_memgraph_url() == "bolt://127.0.0.1:17687"


def test_memgraph_reachable_requires_explicit_url() -> None:
    with pytest.raises(TypeError):
        memgraph_reachable()  # type: ignore[call-arg]
