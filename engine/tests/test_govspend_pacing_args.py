"""GovSpend CLI / load signature defaults (uncapped + paced)."""

from naijaledger.finance.govspend_load_cli import build_parser
from naijaledger.finance.portal_load_cli import build_parser as portal_parser


def test_govspend_cli_default_max_pages_uncapped() -> None:
    args = build_parser().parse_args([])
    assert args.max_pages is None


def test_govspend_cli_max_pages_override() -> None:
    args = build_parser().parse_args(["--max-pages", "3"])
    assert args.max_pages == 3


def test_portal_cli_default_max_rows_uncapped() -> None:
    args = portal_parser().parse_args([])
    assert args.max_rows is None


def test_portal_cli_max_rows_override() -> None:
    args = portal_parser().parse_args(["--source", "osun", "--max-rows", "5"])
    assert args.max_rows == 5
