"""CLI: load BudgIT GovSpend federal payments (accredited public API path)."""

from __future__ import annotations

import argparse
import logging

from naijaledger.archive.storage import create_minio_client
from naijaledger.config import load_settings
from naijaledger.db.connection import create_db_engine
from naijaledger.finance.govspend_load import ATTRIBUTION, run_govspend_load
from naijaledger.finance.loader_pacing import pacing_from_settings

logger = logging.getLogger("naijaledger.finance.govspend_load")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Load BudgIT GovSpend payments via public GET /api/payments/ "
            "(download page offered; bulk POST currently 500). Accredited 2026-12-11. "
            "Default: uncapped + resume after last archived page; LOADER_* pacing/concurrency."
        ),
    )
    parser.add_argument(
        "--max-pages",
        type=int,
        default=None,
        help="Optional smoke-test page cap (~100 rows each). Omit for full load.",
    )
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Re-walk from page 1 (upserts still dedupe on source_ref).",
    )
    parser.add_argument(
        "--no-resume",
        action="store_true",
        help="Ignore checkpoint; start at page 1 without refresh semantics.",
    )
    return parser


def run(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO)
    args = build_parser().parse_args(argv)
    settings = load_settings()
    engine = create_db_engine()
    minio = create_minio_client(settings)
    pacing = pacing_from_settings(settings)
    summary = run_govspend_load(
        engine,
        minio_client=minio,
        bucket=settings.minio_bucket,
        max_pages=args.max_pages,
        pacing=pacing,
        resume=not args.no_resume and not args.refresh,
        refresh=args.refresh,
    )
    line = (
        f"mode={summary.mode}\tpages={summary.pages_fetched}\t"
        f"from={summary.resumed_from_page}\tlast={summary.last_page}\t"
        f"inserted={summary.inserted}\tupdated={summary.updated}\tskipped={summary.skipped}\t"
        f"failed_pages={summary.failed_pages}"
    )
    print(line)
    print(f"attribution={ATTRIBUTION}")
    logger.info("%s", line)
    return 1 if summary.failed_pages > 0 else 0


if __name__ == "__main__":
    raise SystemExit(run())
