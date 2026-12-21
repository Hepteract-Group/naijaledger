"""CLI: rebuild Memgraph finance projection from Postgres (E6.4)."""

from __future__ import annotations

import argparse
import logging
import sys

from naijaledger.db.connection import create_db_engine
from naijaledger.graph.client import (
    MemgraphClient,
    memgraph_reachable,
    resolve_rebuild_memgraph_url,
)
from naijaledger.graph.rebuild import rebuild_finance_graph

logger = logging.getLogger(__name__)


def build_parser() -> argparse.ArgumentParser:
    return argparse.ArgumentParser(
        description="Rebuild Memgraph finance graph from Postgres (idempotent wipe+apply)",
    )


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO)
    build_parser().parse_args(argv)

    try:
        memgraph_url = resolve_rebuild_memgraph_url()
    except ValueError as exc:
        logger.error("%s", exc)
        print(str(exc), file=sys.stderr)
        return 1

    if not memgraph_reachable(memgraph_url):
        logger.error(
            "Memgraph not reachable at %s "
            "(set MEMGRAPH_URL or MEMGRAPH_URI / start docker compose memgraph)",
            memgraph_url,
        )
        return 1

    engine = create_db_engine()
    client = MemgraphClient.from_url(memgraph_url)
    try:
        with engine.connect() as connection:
            stats = rebuild_finance_graph(connection, client)
        print(f"nodes={stats.nodes} relationships={stats.relationships}")
        logger.info("rebuild complete: nodes=%s relationships=%s", stats.nodes, stats.relationships)
        return 0
    finally:
        client.close()
        engine.dispose()


def run() -> None:
    sys.exit(main())


if __name__ == "__main__":
    run()
