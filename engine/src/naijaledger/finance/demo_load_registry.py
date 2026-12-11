"""Startup / demo-load source registry.

``make demo-load`` / ``bootstrap`` / ``local-up`` run every *ready* entry here.
Do not hardcode state lists in the Makefile — add a portal to
``portal_load_cli.PORTAL_SOURCES`` or append a ``StartupSource`` below.

Product default is **uncapped** (full load). Optional ``MAX_ROWS`` /
``MAX_RELEASES`` / ``MAX_PAGES`` (or CLI flags) are operator smoke-test
overrides only — never the startup default.

Opt-in for a new loader
-----------------------
1. **HTML portal leaf** — add the source key + URL to
   ``portal_load_cli.PORTAL_SOURCES`` / ``_PORTAL_URLS`` (and adapter). Portal
   keys are auto-included in startup; no Makefile edit.
2. **Catalog → child artifacts** (Lagos PDF, Jigawa XLSX, Budget Office PDF) —
   add adapter + allowlist in ``catalog_load_cli`` / ``award_registers``, then a
   ``StartupSource`` with ``naijaledger-catalog-load --source …``.
3. **Bulk / CLI loader** (OCP, GovSpend, …) — append a ``StartupSource`` with
   ``kind="cli"``, the console script name, ``cli_args``, and a ``ready``
   predicate (typically “console script installed”). Loader-side licence/seed
   unlocks are owned separately; startup does not gate on sample licence sets.
4. Keep per-source ``make portal-load-*`` / ``make catalog-load-*`` /
   ``make ocp-load`` targets for ops; startup orchestration stays in this
   registry + ``naijaledger-demo-load``.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from importlib.metadata import PackageNotFoundError, entry_points
from typing import Literal

from naijaledger.finance.portal_load_cli import PORTAL_SOURCES

StartupKind = Literal["portal", "cli"]


@dataclass(frozen=True, slots=True)
class ReadyState:
    ready: bool
    reason: str = ""


@dataclass(frozen=True, slots=True)
class DemoCaps:
    """Optional operator smoke-test caps. All ``None`` = uncapped product default."""

    max_rows: int | None = None
    max_releases: int | None = None
    max_pages: int | None = None


CliArgsFn = Callable[[DemoCaps], list[str]]


@dataclass(frozen=True, slots=True)
class StartupSource:
    """One unit that ``naijaledger-demo-load`` may run on local startup."""

    id: str
    kind: StartupKind
    summary: str
    ready: Callable[[], ReadyState]
    # portal key when kind == "portal"
    portal: str | None = None
    # console script name when kind == "cli"
    console_script: str | None = None
    # extra argv after the script name (omit cap flags when DemoCaps fields are None)
    cli_args: CliArgsFn | None = None


def _always_ready() -> ReadyState:
    return ReadyState(ready=True)


def _console_script_installed(script: str) -> bool:
    try:
        eps = entry_points()
    except PackageNotFoundError:
        return False
    selected = (
        eps.select(group="console_scripts")
        if hasattr(eps, "select")
        else eps.get("console_scripts", [])  # type: ignore[attr-defined]
    )
    return script in {ep.name for ep in selected}


def _console_script_ready(script: str) -> Callable[[], ReadyState]:
    def check() -> ReadyState:
        if _console_script_installed(script):
            return ReadyState(ready=True)
        return ReadyState(ready=False, reason=f"cli_not_installed:{script}")

    return check


def _ocp_cli_args(caps: DemoCaps) -> list[str]:
    if caps.max_releases is None:
        return []
    return [f"--max-releases={caps.max_releases}"]


def _govspend_cli_args(caps: DemoCaps) -> list[str]:
    if caps.max_pages is None:
        return []
    return [f"--max-pages={caps.max_pages}"]


def _catalog_cli_args(source: str) -> CliArgsFn:
    def args(caps: DemoCaps) -> list[str]:
        out = [f"--source={source}"]
        if caps.max_rows is not None:
            out.append(f"--max-rows={caps.max_rows}")
        return out

    return args


def _portal_sources() -> tuple[StartupSource, ...]:
    return tuple(
        StartupSource(
            id=f"portal-{key}",
            kind="portal",
            summary=f"HTML portal leaf ({key})",
            ready=_always_ready,
            portal=key,
        )
        for key in PORTAL_SOURCES
    )


def _bulk_cli_sources() -> tuple[StartupSource, ...]:
    return (
        StartupSource(
            id="catalog-lagos",
            kind="cli",
            summary="Lagos award-register PDFs via naijaledger-catalog-load",
            ready=_console_script_ready("naijaledger-catalog-load"),
            console_script="naijaledger-catalog-load",
            cli_args=_catalog_cli_args("lagos"),
        ),
        StartupSource(
            id="catalog-jigawa",
            kind="cli",
            summary="Jigawa contract-report XLSX via naijaledger-catalog-load",
            ready=_console_script_ready("naijaledger-catalog-load"),
            console_script="naijaledger-catalog-load",
            cli_args=_catalog_cli_args("jigawa"),
        ),
        StartupSource(
            id="catalog-budget",
            kind="cli",
            summary="Budget Office appropriation PDFs via naijaledger-catalog-load",
            ready=_console_script_ready("naijaledger-catalog-load"),
            console_script="naijaledger-catalog-load",
            cli_args=_catalog_cli_args("budget"),
        ),
        StartupSource(
            id="ocp-registry",
            kind="cli",
            summary="OCP Data Registry state bulk awards via naijaledger-ocp-load",
            ready=_console_script_ready("naijaledger-ocp-load"),
            console_script="naijaledger-ocp-load",
            cli_args=_ocp_cli_args,
        ),
        StartupSource(
            id="govspend-payments",
            kind="cli",
            summary="GovSpend federal payments via naijaledger-govspend-load",
            ready=_console_script_ready("naijaledger-govspend-load"),
            console_script="naijaledger-govspend-load",
            cli_args=_govspend_cli_args,
        ),
        StartupSource(
            id="site-evidence-fixture",
            kind="cli",
            summary="Fixture community sightings on one award (spec 0054 / #278)",
            ready=_console_script_ready("naijaledger-site-evidence-demo"),
            console_script="naijaledger-site-evidence-demo",
            cli_args=lambda _caps: [],
        ),
    )


def startup_sources() -> tuple[StartupSource, ...]:
    """Full ordered registry: portals first, then bulk CLIs."""
    return _portal_sources() + _bulk_cli_sources()


def ready_startup_sources(
    sources: Sequence[StartupSource] | None = None,
) -> list[tuple[StartupSource, ReadyState]]:
    """Return (source, ready_state) for every registry entry (ready or skipped)."""
    out: list[tuple[StartupSource, ReadyState]] = []
    for source in sources if sources is not None else startup_sources():
        out.append((source, source.ready()))
    return out
