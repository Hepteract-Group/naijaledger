"""Archive Budget Office quarterly budget implementation reports (spec 0059).

Archive only: index → every year folder → every same-origin ``/download`` PDF.
No finance rows are written here. The walk is separate from the appropriation
catalog walk, so neither can change what the other one fetches.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime
from html.parser import HTMLParser
from typing import Any, Literal, TypedDict
from urllib.parse import urljoin, urlparse, urlunparse
from uuid import UUID

import httpx
from minio import Minio
from sqlalchemy.engine import Connection

from naijaledger.config import Settings, load_settings
from naijaledger.fetch.capture import (
    FetchBatchSummary,
    FetchCaptureResult,
    empty_batch_summary,
    persist_fetch_capture,
    record_batch_result,
)
from naijaledger.fetch.link_discovery import has_successful_fetch_for_url, same_origin
from naijaledger.finance.loader_pacing import pace_between_publications, pacing_from_settings
from naijaledger.sources.health import validate_probe_url
from naijaledger.sources.models import SourceRecord

logger = logging.getLogger("naijaledger.fetch.quarterly_reports")

QUARTERLY_REPORTS_URL = (
    "https://budgetoffice.gov.ng/index.php/resources/internal-resources/"
    "reports/quarterly-budget-implementation"
)

ReportKind = Literal[
    "quarterly_bir",
    "consolidated_bir",
    "specialty_bir",
    "related_macro",
    "other_quarterly_folder",
]

_MAX_REDIRECTS = 5
_PDF_MAGIC = b"%PDF-"
_PDF_MAGIC_WINDOW = 1024
# When the portal breaks, Joomla sends its crash page with HTTP 200.
_CRASH_PAGE = b"<title>An Error Occurred"

# The portal prints some years with a letter O ("2O22", "2o25").
_YEAR = re.compile(r"(?<![0-9a-z])2[0o][0-9]{2}(?![0-9a-z])")
# Every ordinal counts, so "First & Second Quarter" reads as two quarters, not one.
_QUARTER = re.compile(r"\b(?:q([1-4])|(first|second|third|fourth|1st|2nd|3rd|4th))\b")
_QUARTER_WORDS = {
    **{"first": 1, "second": 2, "third": 3, "fourth": 4},
    **{"1st": 1, "2nd": 2, "3rd": 3, "4th": 4},
}
_IMPLEMENTATION_REPORT = re.compile(r"\bbudget impl[ei]mentation reports?\b|\bbirs?\b")


class ReportLabels(TypedDict):
    report_kind: ReportKind
    fiscal_year: int | None
    quarter: int | None


class ReportLink(TypedDict):
    url: str
    title: str


class _AnchorExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.anchors: list[tuple[str, str]] = []
        self._href: str | None = None
        self._text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "a":
            self._href = (dict(attrs).get("href") or "").strip() or None
            self._text = []

    def handle_data(self, data: str) -> None:
        if self._href is not None:
            self._text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._href is not None:
            self.anchors.append((self._href, " ".join("".join(self._text).split())))
            self._href = None


def _anchors(html: bytes, *, base_url: str) -> list[tuple[str, str]]:
    parser = _AnchorExtractor()
    parser.feed(html.decode("utf-8", errors="replace"))
    joined = [(_join(base_url, href), label) for href, label in parser.anchors]
    return [(url, label) for url, label in joined if url is not None]


def _join(base_url: str, href: str) -> str | None:
    """Resolve a link the portal sent. A malformed one is dropped, not raised."""
    try:
        return urljoin(base_url, href)
    except ValueError:
        return None


def _is_fetchable(url: str) -> bool:
    try:
        # httpx sends the request, and refuses links that urllib accepts.
        sent = httpx.URL(url)
        # HTTPS only: a downgraded file could be swapped in transit.
        if sent.scheme != "https" or sent.port is not None:
            return False
        if not same_origin(QUARTERLY_REPORTS_URL, str(sent)):
            return False
        validate_probe_url(str(sent))
    except (ValueError, httpx.InvalidURL):
        return False
    return True


def is_quarterly_reports_index(url: str) -> bool:
    return url.rstrip("/") == QUARTERLY_REPORTS_URL


def extract_year_folder_links(html: bytes) -> list[str]:
    """Every folder directly under the index, newest first. Slugs are irregular."""
    prefix = urlparse(QUARTERLY_REPORTS_URL).path + "/"
    folders: set[str] = set()
    for url, _label in _anchors(html, base_url=QUARTERLY_REPORTS_URL):
        parsed = urlparse(url)
        slug = parsed.path.removeprefix(prefix).rstrip("/")
        if not parsed.path.startswith(prefix) or not slug or "/" in slug:
            continue
        if _is_fetchable(url):
            folders.add(urlunparse(parsed._replace(path=prefix + slug, query="", fragment="")))
    return sorted(folders, reverse=True)


def extract_report_links(html: bytes, *, base_url: str) -> list[ReportLink]:
    """Every same-origin ``/download`` on a year folder, with its printed title."""
    titles: dict[str, str] = {}
    for url, label in _anchors(html, base_url=base_url):
        if not urlparse(url).path.rstrip("/").endswith("/download") or not _is_fetchable(url):
            continue
        # Each file is linked twice: once by title, once by a "Download" button.
        printed = "" if label.lower() == "download" else label
        titles[url] = titles.get(url) or printed
    return [
        ReportLink(url=url, title=title or _slug_words(url).split("/")[-1])
        for url, title in titles.items()
    ]


def _slug_words(url: str) -> str:
    path = urlparse(url).path.removeprefix(urlparse(QUARTERLY_REPORTS_URL).path)
    path = path.removeprefix("/index.php").rstrip("/").removesuffix("/download")
    return re.sub(r"[-_]+", " ", path.strip("/"))


def _single(values: set[int]) -> int | None:
    return values.pop() if len(values) == 1 else None


def _printed_years(text: str) -> set[int]:
    return {int(match.replace("o", "0")) for match in _YEAR.findall(text)}


def _printed_quarters(text: str) -> set[int]:
    quarter_word = "quarter" in text
    return {
        int(digit) if digit else _QUARTER_WORDS[word]
        for digit, word in _QUARTER.findall(text)
        if digit or quarter_word
    }


def label_report(*, title: str, url: str) -> ReportLabels:
    """Tag a report from what the portal prints. Ambiguous or absent → None."""
    printed = " ".join(re.sub(r"[^a-z0-9]+", " ", title.lower()).split())
    path = _slug_words(url).lower()
    text = f"{printed} / {path}"
    quarters = _printed_quarters(printed) or _printed_quarters(path)
    years = _printed_years(printed) or _printed_years(path)

    kind: ReportKind = "other_quarterly_folder"
    if "unity school" in text:
        kind = "specialty_bir"
    elif "macroeconomic" in text or "financial analysis" in text:
        kind = "related_macro"
    elif "consolidated" in text:
        kind = "consolidated_bir"
    elif quarters and _IMPLEMENTATION_REPORT.search(text):
        kind = "quarterly_bir"
    return ReportLabels(report_kind=kind, fiscal_year=_single(years), quarter=_single(quarters))


def _get_same_origin(http_client: httpx.Client, url: str) -> tuple[httpx.Response, str | None]:
    """GET without ever leaving the portal or entering its login page."""
    response = http_client.get(url, follow_redirects=False)
    for _ in range(_MAX_REDIRECTS):
        if not response.has_redirect_location:
            return response, None
        target = _join(str(response.url), response.headers["location"])
        if target is None or not _is_fetchable(target):
            return response, "off_origin"
        if "view=login" in urlparse(target).query:
            return response, "login_required"
        response = http_client.get(target, follow_redirects=False)
    return response, "too_many_redirects"


def _refusal(response: httpx.Response, *, expect_pdf: bool) -> str | None:
    if response.status_code >= 300:
        return f"http_error: HTTP {response.status_code}"
    if not response.content:
        return "empty_body"
    if not expect_pdf and not urlparse(str(response.url)).path.startswith(
        urlparse(QUARTERLY_REPORTS_URL).path
    ):
        return "redirected_away"
    if not expect_pdf and _CRASH_PAGE in response.content:
        return "portal_error"
    if expect_pdf and _PDF_MAGIC not in response.content[:_PDF_MAGIC_WINDOW]:
        return "not_pdf"
    return None


def _capture(
    connection: Connection,
    source: SourceRecord,
    *,
    url: str,
    title: str,
    meta: dict[str, Any],
    expect_pdf: bool,
    http_client: httpx.Client,
    minio_client: Minio,
    bucket: str,
    requested_at: datetime,
) -> tuple[FetchCaptureResult, bytes]:
    """Fetch one page or PDF. A refused body is a failed fetch, so it is retried."""
    response: httpx.Response | None = None
    try:
        response, error = _get_same_origin(http_client, url)
        error = error or _refusal(response, expect_pdf=expect_pdf)
    except httpx.HTTPError as exc:
        error = f"http_error: {exc!r}"
    body = response.content if response is not None and error is None else b""
    result = persist_fetch_capture(
        connection,
        source,
        url=url,
        requested_at=requested_at,
        status_code=response.status_code if response is not None else None,
        body=body or None,
        headers=dict(response.headers) if response is not None else None,
        error=error,
        minio_client=minio_client,
        bucket=bucket,
        document_meta=meta,
        document_title=title,
    )
    return result, body


def _discovery(catalog_url: str, document_id: UUID, fetch_id: UUID, kind: str) -> dict[str, str]:
    """Where the link was found. ``kind`` names the page that listed it (spec 0059 §4)."""
    return {
        "catalog_url": catalog_url,
        "parent_document_id": str(document_id),
        "parent_fetch_id": str(fetch_id),
        "kind": kind,
    }


def fetch_quarterly_reports(
    connection: Connection,
    source: SourceRecord,
    *,
    index_result: FetchCaptureResult,
    index_html: bytes,
    http_client: httpx.Client,
    minio_client: Minio,
    bucket: str,
    requested_at: datetime,
    settings: Settings | None = None,
) -> FetchBatchSummary:
    """Archive every listed report. No folder cap, file cap or size gate (spec 0059)."""
    summary = empty_batch_summary()
    index_document_id = index_result["document_id"]
    if not index_result["ok"] or index_document_id is None:
        return summary
    pacing = pacing_from_settings(settings or load_settings())
    folders = extract_year_folder_links(index_html)
    if not folders:
        # The page itself was a 200, so without this a broken portal looks like a clean run.
        no_folders = persist_fetch_capture(
            connection,
            source,
            url=QUARTERLY_REPORTS_URL,
            requested_at=requested_at,
            status_code=None,
            body=None,
            headers=None,
            error="no_year_folders",
            minio_client=minio_client,
            bucket=bucket,
        )
        record_batch_result(summary, no_folders)
        return summary
    seen: set[str] = set()
    already_archived = 0

    for folder_url in folders:
        folder_result, folder_html = _capture(
            connection,
            source,
            url=folder_url,
            title=_slug_words(folder_url),
            meta={
                "discovery": _discovery(
                    QUARTERLY_REPORTS_URL,
                    index_document_id,
                    index_result["fetch_record_id"],
                    "budget_office_quarterly_index",
                )
            },
            expect_pdf=False,
            http_client=http_client,
            minio_client=minio_client,
            bucket=bucket,
            requested_at=requested_at,
        )
        record_batch_result(summary, folder_result)
        pace_between_publications(pacing)
        folder_document_id = folder_result["document_id"]
        if folder_document_id is None:
            continue

        links = extract_report_links(folder_html, base_url=folder_url)
        if not links:
            logger.warning("quarterly reports: no files listed on %s", folder_url)
        for link in links:
            url = link["url"]
            if url in seen:
                continue
            seen.add(url)
            if has_successful_fetch_for_url(connection, source_id=source.id, url=url):
                already_archived += 1
                continue
            report_result, _body = _capture(
                connection,
                source,
                url=url,
                title=link["title"],
                meta={
                    "discovery": _discovery(
                        folder_url,
                        folder_document_id,
                        folder_result["fetch_record_id"],
                        "budget_office_quarterly_year_page",
                    ),
                    **label_report(title=link["title"], url=url),
                },
                expect_pdf=True,
                http_client=http_client,
                minio_client=minio_client,
                bucket=bucket,
                requested_at=requested_at,
            )
            record_batch_result(summary, report_result)
            pace_between_publications(pacing)

    logger.info(
        "quarterly reports: folders=%d listed=%d already_archived=%d succeeded=%d failed=%d",
        len(folders),
        len(seen),
        already_archived,
        summary["succeeded"],
        summary["failed"],
    )
    return summary
