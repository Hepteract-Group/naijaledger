"""Demo-load sets an explicit live Memgraph URI before rebuild (spec 0068)."""

from __future__ import annotations

import os
from types import SimpleNamespace

import pytest

from naijaledger.finance import demo_load_cli
from naijaledger.finance.demo_load_cli import _ensure_explicit_live_rebuild_uri
from naijaledger.graph.client import LIVE_MEMGRAPH_URL, resolve_rebuild_memgraph_url


def test_demo_load_sets_live_uri_when_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MEMGRAPH_URL", raising=False)
    monkeypatch.delenv("MEMGRAPH_URI", raising=False)
    _ensure_explicit_live_rebuild_uri()
    assert os.environ["MEMGRAPH_URI"] == LIVE_MEMGRAPH_URL


def test_demo_load_preserves_explicit_uri(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MEMGRAPH_URL", raising=False)
    monkeypatch.setenv("MEMGRAPH_URI", "bolt://127.0.0.1:17687")
    _ensure_explicit_live_rebuild_uri()
    assert os.environ["MEMGRAPH_URI"] == "bolt://127.0.0.1:17687"


def test_demo_load_log_matches_rebuild_resolution_when_urls_differ(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """MEMGRAPH_URL wins for rebuild; the log must name that same URI."""
    monkeypatch.setenv("MEMGRAPH_URL", "bolt://localhost:7687")
    monkeypatch.setenv("MEMGRAPH_URI", "bolt://127.0.0.1:17687")
    assert resolve_rebuild_memgraph_url() == "bolt://localhost:7687"

    rebuild_calls: list[object] = []
    logged: list[str] = []

    def _log_info(msg: str, *args: object) -> None:
        logged.append(msg % args if args else msg)

    monkeypatch.setattr(demo_load_cli, "ready_startup_sources", lambda: [])
    monkeypatch.setattr(
        demo_load_cli,
        "graph_rebuild_main",
        lambda _argv=None: rebuild_calls.append(_argv) or 0,
    )
    monkeypatch.setattr(demo_load_cli, "load_settings", lambda: object())
    monkeypatch.setattr(
        demo_load_cli,
        "pacing_from_settings",
        lambda _settings: SimpleNamespace(concurrency=1, publication_delay_s=0.0),
    )
    monkeypatch.setattr(demo_load_cli.logger, "info", _log_info)

    with pytest.raises(SystemExit) as exited:
        # No ready sources → exit 1 after graph-rebuild; still exercises the log.
        demo_load_cli.run([])
    assert exited.value.code == 1

    assert rebuild_calls == [[]]
    assert "demo-load: graph-rebuild (bolt://localhost:7687)" in logged
    assert not any("17687" in message for message in logged)
