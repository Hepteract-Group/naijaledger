"""Smoke tests for graph rebuild CLI entrypoint."""

from __future__ import annotations

from contextlib import contextmanager
from types import SimpleNamespace
from typing import Any

import pytest

from naijaledger.graph.rebuild import RebuildStats
from naijaledger.graph.rebuild_cli import build_parser, main


def _fake_engine() -> SimpleNamespace:
    @contextmanager
    def _connect() -> Any:
        yield object()

    return SimpleNamespace(connect=_connect, dispose=lambda: None)


def test_build_parser_accepts_empty_argv() -> None:
    args = build_parser().parse_args([])
    assert args is not None


def test_main_refuses_default_live_uri(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("MEMGRAPH_URL", raising=False)
    monkeypatch.delenv("MEMGRAPH_URI", raising=False)
    probed: list[str] = []

    def _probe(url: str | None = None) -> bool:
        probed.append(url or "")
        return False

    monkeypatch.setattr("naijaledger.graph.rebuild_cli.memgraph_reachable", _probe)
    assert main([]) == 1
    err = capsys.readouterr().err
    assert "refused the live default" in err
    assert "bolt://localhost:7687" in err
    assert probed == []


def test_main_exits_nonzero_when_memgraph_unreachable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MEMGRAPH_URI", "bolt://127.0.0.1:17687")
    monkeypatch.setattr(
        "naijaledger.graph.rebuild_cli.memgraph_reachable",
        lambda _url=None: False,
    )
    assert main([]) == 1


def test_main_success_prints_stats_and_closes_client(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    closes: list[str] = []
    opened: list[str | None] = []

    class FakeClient:
        def close(self) -> None:
            closes.append("closed")

    monkeypatch.setenv("MEMGRAPH_URI", "bolt://127.0.0.1:17687")
    monkeypatch.setattr(
        "naijaledger.graph.rebuild_cli.memgraph_reachable",
        lambda url=None: opened.append(url) or True,
    )
    monkeypatch.setattr(
        "naijaledger.graph.rebuild_cli.create_db_engine",
        _fake_engine,
    )
    monkeypatch.setattr(
        "naijaledger.graph.rebuild_cli.MemgraphClient",
        SimpleNamespace(from_url=lambda url=None: opened.append(url) or FakeClient()),
    )
    monkeypatch.setattr(
        "naijaledger.graph.rebuild_cli.rebuild_finance_graph",
        lambda _conn, _graph: RebuildStats(nodes=3, relationships=2),
    )

    assert main([]) == 0
    assert capsys.readouterr().out.strip() == "nodes=3 relationships=2"
    assert closes == ["closed"]
    assert opened == ["bolt://127.0.0.1:17687", "bolt://127.0.0.1:17687"]


def test_main_closes_client_when_rebuild_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    closes: list[str] = []

    class FakeClient:
        def close(self) -> None:
            closes.append("closed")

    monkeypatch.setenv("MEMGRAPH_URI", "bolt://localhost:7687")
    monkeypatch.setattr(
        "naijaledger.graph.rebuild_cli.memgraph_reachable",
        lambda _url=None: True,
    )
    monkeypatch.setattr(
        "naijaledger.graph.rebuild_cli.create_db_engine",
        _fake_engine,
    )
    monkeypatch.setattr(
        "naijaledger.graph.rebuild_cli.MemgraphClient",
        SimpleNamespace(from_url=lambda _url=None: FakeClient()),
    )

    def _boom(_conn: object, _graph: object) -> RebuildStats:
        raise RuntimeError("rebuild failed")

    monkeypatch.setattr("naijaledger.graph.rebuild_cli.rebuild_finance_graph", _boom)

    with pytest.raises(RuntimeError, match="rebuild failed"):
        main([])
    assert closes == ["closed"]
