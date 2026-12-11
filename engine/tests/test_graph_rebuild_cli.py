"""Smoke tests for graph rebuild CLI entrypoint."""

from __future__ import annotations

from naijaledger.graph.rebuild_cli import build_parser, main


def test_build_parser_accepts_empty_argv() -> None:
    args = build_parser().parse_args([])
    assert args is not None


def test_main_exits_nonzero_when_memgraph_unreachable(monkeypatch) -> None:
    monkeypatch.setattr(
        "naijaledger.graph.rebuild_cli.memgraph_reachable",
        lambda: False,
    )
    assert main([]) == 1
