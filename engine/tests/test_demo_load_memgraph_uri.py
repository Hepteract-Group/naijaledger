"""Demo-load sets an explicit live Memgraph URI before rebuild (spec 0068)."""

from __future__ import annotations

import os

import pytest

from naijaledger.finance.demo_load_cli import _ensure_explicit_live_rebuild_uri
from naijaledger.graph.client import LIVE_MEMGRAPH_URL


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
