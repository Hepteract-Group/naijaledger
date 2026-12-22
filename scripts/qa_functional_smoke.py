#!/usr/bin/env python3
"""Functional smoke against a running local NaijaLedger stack.

Read-only HTTP checks. Does not start, stop, migrate, or load data.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from typing import Any
from urllib.parse import urljoin

PRIMARY_API_PATHS = (
    "/api/v1/sources",
    "/api/v1/facets",
    "/api/v1/map/states",
    "/api/v1/graph/subgraph",
    "/api/v1/stories",
    "/api/v1/parties",
    "/api/v1/tenders?limit=1",
)


def fetch(url: str, timeout: float) -> tuple[int, bytes]:
    request = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return int(response.status), response.read()
    except urllib.error.HTTPError as exc:
        return int(exc.code), exc.read()


def fail(message: str, failures: list[str]) -> None:
    failures.append(message)
    print(f"FAIL  {message}")


def ok(message: str) -> None:
    print(f"OK    {message}")


def expect_status(
    label: str,
    url: str,
    timeout: float,
    failures: list[str],
    allowed: set[int] | None = None,
) -> tuple[int, bytes]:
    allowed_codes = allowed or {200}
    try:
        status, body = fetch(url, timeout)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        fail(f"{label}: {url} raised {exc}", failures)
        return 0, b""
    if status == 429:
        fail(f"{label}: {url} returned HTTP 429", failures)
    elif status not in allowed_codes:
        fail(f"{label}: {url} returned HTTP {status}", failures)
    else:
        ok(f"{label}: {url} → {status}")
    return status, body


def parse_json(label: str, body: bytes, failures: list[str]) -> Any:
    try:
        return json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        fail(f"{label}: response was not JSON ({exc})", failures)
        return None


def first_item_id(payload: Any) -> str | None:
    if not isinstance(payload, dict):
        return None
    items = payload.get("items")
    if not isinstance(items, list) or not items:
        return None
    first = items[0]
    if isinstance(first, dict) and isinstance(first.get("id"), str):
        return first["id"]
    return None


def run_smoke(web_base: str, engine_base: str, timeout: float, require_rows: bool) -> int:
    failures: list[str] = []
    web = web_base.rstrip("/") + "/"
    engine = engine_base.rstrip("/") + "/"

    expect_status("engine health", urljoin(engine, "health"), timeout, failures)
    expect_status("vite proxy health", urljoin(web, "api/health"), timeout, failures)

    for path in PRIMARY_API_PATHS:
        expect_status("primary API", urljoin(web, path.lstrip("/")), timeout, failures)

    tenders_status, tenders_body = expect_status(
        "tenders list",
        urljoin(web, "api/v1/tenders?limit=1"),
        timeout,
        failures,
    )
    tender_id = None
    if tenders_status == 200:
        payload = parse_json("tenders list", tenders_body, failures)
        tender_id = first_item_id(payload)
        if require_rows and tender_id is None:
            fail("tenders list: expected at least one row after demo load", failures)
        elif tender_id is None:
            ok("tenders list: empty 200 (honest empty, not a 5xx)")
        else:
            ok(f"tenders list: first id {tender_id}")

    if tender_id:
        for suffix in ("", "/journey", "/provenance"):
            expect_status(
                "tender drill-down",
                urljoin(web, f"api/v1/tenders/{tender_id}{suffix}"),
                timeout,
                failures,
            )

    sources_status, sources_body = expect_status(
        "sources list",
        urljoin(web, "api/v1/sources?limit=1"),
        timeout,
        failures,
    )
    if sources_status == 200:
        source_id = first_item_id(parse_json("sources list", sources_body, failures))
        if source_id:
            expect_status(
                "source detail",
                urljoin(web, f"api/v1/sources/{source_id}"),
                timeout,
                failures,
            )

    if failures:
        print(f"\n{len(failures)} functional check(s) failed.")
        return 1
    print("\nFunctional smoke passed.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--web", default="http://127.0.0.1:5173")
    parser.add_argument("--engine", default="http://127.0.0.1:8000")
    parser.add_argument("--timeout", type=float, default=15.0)
    parser.add_argument(
        "--require-rows",
        action="store_true",
        help="Fail if /api/v1/tenders has no items (use after demo load).",
    )
    args = parser.parse_args()
    return run_smoke(args.web, args.engine, args.timeout, args.require_rows)


if __name__ == "__main__":
    sys.exit(main())
