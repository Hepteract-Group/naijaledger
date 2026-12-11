"""GovSpend CLI / load signature defaults (uncapped + paced + resume)."""

from naijaledger.finance.govspend_load_cli import build_parser
from naijaledger.finance.ocp_load_cli import build_parser as ocp_parser
from naijaledger.finance.portal_load_cli import build_parser as portal_parser


def test_govspend_cli_default_max_pages_uncapped() -> None:
    args = build_parser().parse_args([])
    assert args.max_pages is None
    assert args.refresh is False
    assert args.no_resume is False


def test_govspend_cli_max_pages_override() -> None:
    args = build_parser().parse_args(["--max-pages", "3"])
    assert args.max_pages == 3


def test_govspend_cli_refresh_flag() -> None:
    args = build_parser().parse_args(["--refresh"])
    assert args.refresh is True


def test_govspend_cli_no_resume_flag() -> None:
    args = build_parser().parse_args(["--no-resume"])
    assert args.no_resume is True


def test_ocp_cli_refresh_flag() -> None:
    args = ocp_parser().parse_args(["--refresh"])
    assert args.refresh is True
    assert ocp_parser().parse_args([]).refresh is False


def test_portal_cli_default_max_rows_uncapped() -> None:
    args = portal_parser().parse_args([])
    assert args.max_rows is None


def test_portal_cli_max_rows_override() -> None:
    args = portal_parser().parse_args(["--source", "osun", "--max-rows", "5"])
    assert args.max_rows == 5
