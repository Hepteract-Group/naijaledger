"""Unit tests for GovSpend / OCP fetch resume checkpoints (no network)."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

from naijaledger.finance.govspend_load import max_loaded_govspend_page
from naijaledger.finance.ocp_load import publication_already_loaded


def test_max_loaded_govspend_page_none() -> None:
    connection = MagicMock()
    connection.execute.return_value.first.return_value = SimpleNamespace(max_page=None)
    assert max_loaded_govspend_page(connection) == 0


def test_max_loaded_govspend_page_value() -> None:
    connection = MagicMock()
    connection.execute.return_value.first.return_value = SimpleNamespace(max_page=42)
    assert max_loaded_govspend_page(connection) == 42


def test_publication_already_loaded_false() -> None:
    connection = MagicMock()
    connection.execute.return_value.first.return_value = None
    assert publication_already_loaded(connection, "102") is False


def test_publication_already_loaded_true() -> None:
    connection = MagicMock()
    connection.execute.return_value.first.return_value = (1,)
    assert publication_already_loaded(connection, "102") is True
