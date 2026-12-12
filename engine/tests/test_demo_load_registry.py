"""Startup / demo-load registry — uncapped by default, extensible, no hardcoded Makefile list."""

from __future__ import annotations

from naijaledger.finance.demo_load_registry import (
    DemoCaps,
    ready_startup_sources,
    startup_sources,
)
from naijaledger.finance.portal_load_cli import _PORTAL_URLS, PORTAL_SOURCES


def test_portal_sources_align_with_url_map() -> None:
    assert set(PORTAL_SOURCES) == set(_PORTAL_URLS)
    assert PORTAL_SOURCES == (
        "ekiti",
        "anambra",
        "osun",
        "kogi",
        "sokoto",
        "benue",
        "adamawa",
    )


def test_startup_registry_includes_every_portal_leaf() -> None:
    ids = {s.id for s in startup_sources()}
    for key in PORTAL_SOURCES:
        assert f"portal-{key}" in ids


def test_startup_registry_registers_ocp_and_govspend_clis() -> None:
    by_id = {s.id: s for s in startup_sources()}
    ocp = by_id["ocp-registry"]
    gov = by_id["govspend-payments"]
    assert ocp.kind == "cli"
    assert ocp.console_script == "naijaledger-ocp-load"
    assert ocp.cli_args is not None
    # Uncapped default → no argv flags
    assert ocp.cli_args(DemoCaps()) == []
    assert ocp.cli_args(DemoCaps(max_releases=50)) == ["--max-releases=50"]
    assert gov.kind == "cli"
    assert gov.console_script == "naijaledger-govspend-load"
    assert gov.cli_args is not None
    assert gov.cli_args(DemoCaps()) == []
    assert gov.cli_args(DemoCaps(max_pages=2)) == ["--max-pages=2"]


def test_startup_registry_registers_catalog_loaders() -> None:
    by_id = {s.id: s for s in startup_sources()}
    for key in ("lagos", "jigawa", "budget"):
        entry = by_id[f"catalog-{key}"]
        assert entry.kind == "cli"
        assert entry.console_script == "naijaledger-catalog-load"
        assert entry.cli_args is not None
        assert entry.cli_args(DemoCaps()) == [f"--source={key}"]
        assert entry.cli_args(DemoCaps(max_rows=5)) == [
            f"--source={key}",
            "--max-rows=5",
        ]


def test_ocp_ready_when_cli_installed_no_licence_gate() -> None:
    rows = {s.id: state for s, state in ready_startup_sources()}
    # Startup does not gate on signed licence count; unlock audit is a separate worker.
    assert rows["ocp-registry"].ready is True
    assert rows["ocp-registry"].reason == ""


def test_portals_always_ready() -> None:
    for source, state in ready_startup_sources():
        if source.kind == "portal":
            assert state.ready is True


def test_govspend_ready_when_cli_installed() -> None:
    rows = {s.id: state for s, state in ready_startup_sources()}
    state = rows["govspend-payments"]
    if state.ready:
        assert state.reason == ""
    else:
        assert "cli_not_installed" in state.reason


def test_demo_caps_default_uncapped() -> None:
    caps = DemoCaps()
    assert caps.max_rows is None
    assert caps.max_releases is None
    assert caps.max_pages is None
