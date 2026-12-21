"""CLI: local startup / demo load — every ready registry source + graph rebuild.

Invoked by ``make demo-load``. Iterates ``demo_load_registry.startup_sources()``;
does not hardcode state lists. Product default is **uncapped**. See the registry
module docstring for opt-in rules.
"""

from __future__ import annotations

import argparse
import logging
import os
import subprocess
import sys
from typing import Any, Never

from naijaledger.config import load_settings
from naijaledger.db.connection import create_db_engine
from naijaledger.finance.demo_load_registry import (
    DemoCaps,
    ReadyState,
    StartupSource,
    ready_startup_sources,
)
from naijaledger.finance.loader_pacing import pace_between_publications, pacing_from_settings
from naijaledger.finance.portal_load_cli import PortalSource, run_portal_vertical_slice
from naijaledger.graph.client import LIVE_MEMGRAPH_URL
from naijaledger.graph.rebuild_cli import main as graph_rebuild_main

logger = logging.getLogger("naijaledger.finance.demo_load")


def _ensure_explicit_live_rebuild_uri() -> None:
    """Demo-load rebuilds the live local-run graph with an explicit URI (spec 0068)."""
    if os.environ.get("MEMGRAPH_URL", "").strip() or os.environ.get("MEMGRAPH_URI", "").strip():
        return
    os.environ["MEMGRAPH_URI"] = LIVE_MEMGRAPH_URL


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Local startup load: every ready registry source (uncapped by default), "
            "then graph-rebuild. Caps are optional smoke-test overrides only."
        ),
    )
    parser.add_argument(
        "--max-rows",
        type=int,
        default=None,
        help="Optional portal release cap (also MAX_ROWS). Default: uncapped.",
    )
    parser.add_argument(
        "--max-releases",
        type=int,
        default=None,
        help="Optional OCP per-publication release cap (also MAX_RELEASES). Default: uncapped.",
    )
    parser.add_argument(
        "--max-pages",
        type=int,
        default=None,
        help="Optional GovSpend page cap (also MAX_PAGES). Default: uncapped (all pages).",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="Print registry readiness and exit (no load)",
    )
    parser.add_argument(
        "--skip-graph",
        action="store_true",
        help="Skip Memgraph rebuild (tests / partial runs)",
    )
    return parser


def _env_optional_int(name: str) -> int | None:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return None
    return int(raw)


def _run_portal(source: StartupSource, *, max_rows: int | None) -> dict[str, Any]:
    if source.portal is None:
        msg = f"portal source {source.id} missing portal key"
        raise RuntimeError(msg)
    portal: PortalSource = source.portal  # type: ignore[assignment]
    engine = create_db_engine()
    return run_portal_vertical_slice(engine, source=portal, max_rows=max_rows)


def _run_cli(source: StartupSource, *, caps: DemoCaps) -> None:
    script = source.console_script
    if script is None:
        msg = f"cli source {source.id} missing console_script"
        raise RuntimeError(msg)
    extra = source.cli_args(caps) if source.cli_args is not None else []
    cmd = [script, *extra]
    logger.info("demo-load: exec %s", " ".join(cmd))
    result = subprocess.run(cmd, check=False, env={**os.environ})
    if result.returncode != 0:
        msg = f"{script} exited {result.returncode}"
        raise RuntimeError(msg)


def _print_registry(rows: list[tuple[StartupSource, ReadyState]]) -> None:
    print("id\tkind\tready\treason\tsummary")
    for source, state in rows:
        print(
            f"{source.id}\t{source.kind}\t"
            f"{'yes' if state.ready else 'no'}\t{state.reason}\t{source.summary}"
        )


def _dispatch(source: StartupSource, *, caps: DemoCaps) -> None:
    kind = source.kind
    if kind == "portal":
        summary = _run_portal(source, max_rows=caps.max_rows)
        print(f"{source.id}\t{summary}")
        return
    if kind == "cli":
        _run_cli(source, caps=caps)
        return
    unreachable: Never = kind
    raise RuntimeError(f"unknown startup kind: {unreachable}")


def run(argv: list[str] | None = None) -> None:
    logging.basicConfig(level=logging.INFO)
    args = build_parser().parse_args(argv)
    caps = DemoCaps(
        max_rows=args.max_rows if args.max_rows is not None else _env_optional_int("MAX_ROWS"),
        max_releases=(
            args.max_releases
            if args.max_releases is not None
            else _env_optional_int("MAX_RELEASES")
        ),
        max_pages=(
            args.max_pages if args.max_pages is not None else _env_optional_int("MAX_PAGES")
        ),
    )

    rows = ready_startup_sources()
    if args.list:
        _print_registry(rows)
        return

    if caps.max_rows is None and caps.max_releases is None and caps.max_pages is None:
        logger.info("demo-load: uncapped product default (no MAX_* / --max-* set)")
    else:
        logger.info("demo-load: operator caps active caps=%s", caps)

    failed: list[str] = []
    skipped: list[str] = []
    ok = 0
    ran_any = False
    pacing = pacing_from_settings(load_settings())

    logger.info(
        "demo-load: paced sequential run (concurrency=%s, publication_delay=%.2fs); "
        "loaders apply LOADER_* backoff on 429/5xx",
        pacing.concurrency,
        pacing.publication_delay_s,
    )

    for source, state in rows:
        if not state.ready:
            logger.info(
                "demo-load: skip %s (%s) — %s",
                source.id,
                source.kind,
                state.reason or "not ready",
            )
            skipped.append(f"{source.id}:{state.reason or 'not_ready'}")
            continue
        if ran_any:
            pace_between_publications(pacing)
        logger.info("demo-load: run %s (%s)", source.id, source.kind)
        try:
            _dispatch(source, caps=caps)
            ok += 1
            ran_any = True
        except Exception as exc:  # noqa: BLE001 — continue remaining sources
            logger.warning(
                "demo-load: WARNING — %s failed (%s); continuing",
                source.id,
                exc,
            )
            failed.append(source.id)
            ran_any = True

    if not args.skip_graph:
        _ensure_explicit_live_rebuild_uri()
        logger.info(
            "demo-load: graph-rebuild (MEMGRAPH_URI=%s)",
            os.environ.get("MEMGRAPH_URI") or os.environ.get("MEMGRAPH_URL"),
        )
        code = graph_rebuild_main([])
        if code != 0:
            print("demo-load failed: graph-rebuild exited non-zero", file=sys.stderr)
            raise SystemExit(1)

    if ok == 0:
        print(
            f"demo-load failed: no startup sources loaded. failed={failed} skipped={skipped}",
            file=sys.stderr,
        )
        raise SystemExit(1)

    if failed:
        print(
            f"demo-load complete with partial failure: {failed} "
            f"({ok} source(s) ok; skipped={skipped})."
        )
    else:
        print(f"demo-load complete ({ok} source(s) ok; skipped={skipped or ['none']}).")
    print(
        "Startup default is uncapped. Optional smoke caps: MAX_ROWS / MAX_RELEASES / MAX_PAGES. "
        "Opt in new sources via engine/src/naijaledger/finance/demo_load_registry.py."
    )


if __name__ == "__main__":
    run()
