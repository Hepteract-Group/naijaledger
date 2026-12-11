"""Unit tests for GovSpend / OCP fetch resume checkpoints (no network)."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

from naijaledger.finance.govspend_load import max_loaded_govspend_page
from naijaledger.finance.ocp_load import publication_already_loaded


def test_max_loaded_govspend_page_none() -> None:
    connection = MagicMock()
    connection.execute.return_value.all.return_value = []
    assert max_loaded_govspend_page(connection) == 0


def test_max_loaded_govspend_page_contiguous_prefix() -> None:
    connection = MagicMock()
    connection.execute.return_value.all.return_value = [
        SimpleNamespace(page=1),
        SimpleNamespace(page=2),
        SimpleNamespace(page=4),
    ]
    # Hole at page 3 → resume after contiguous prefix 2.
    assert max_loaded_govspend_page(connection) == 2


def test_max_loaded_govspend_page_full_prefix() -> None:
    connection = MagicMock()
    connection.execute.return_value.all.return_value = [
        SimpleNamespace(page=1),
        SimpleNamespace(page=2),
        SimpleNamespace(page=3),
    ]
    assert max_loaded_govspend_page(connection) == 3


def test_publication_already_loaded_false() -> None:
    connection = MagicMock()
    connection.execute.return_value.first.return_value = None
    assert publication_already_loaded(connection, "102") is False


def test_publication_already_loaded_true() -> None:
    connection = MagicMock()
    connection.execute.return_value.first.return_value = (1,)
    assert publication_already_loaded(connection, "102") is True
