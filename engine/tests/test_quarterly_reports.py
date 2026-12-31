"""Spec 0059: archive Budget Office quarterly budget implementation reports."""

from collections.abc import Callable
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from unittest.mock import MagicMock

import httpx
import pytest
from sqlalchemy import text

from naijaledger.archive.types import ArchiveStoreResult
from naijaledger.fetch.capture import FetchBatchSummary, empty_batch_summary
from naijaledger.fetch.quarterly_reports import (
    QUARTERLY_REPORTS_URL,
    extract_report_links,
    extract_year_folder_links,
    label_report,
)
from naijaledger.fetch.static import static_fetch_source
from naijaledger.finance.adapters import adapter_for_source
from naijaledger.finance.award_registers import is_budget_appropriation_candidate
from naijaledger.seeds.catalog import SEED_CATALOG, seed_entry_stays_proposed
from naijaledger.sources.models import SourceRecord
from naijaledger.sources.service import approve_source, create_source

_FIXTURES = Path(__file__).parent / "fixtures" / "budget_office_quarterly"
_LOGIN = "https://budgetoffice.gov.ng/index.php?option=com_users&view=login&return=abc"
_NOW = datetime(2026, 12, 27, 12, 0, tzinfo=UTC)

Handler = Callable[[str], httpx.Response]


def _page(slug: str) -> bytes:
    return (_FIXTURES / f"{slug}.html").read_bytes()


def _folders() -> list[str]:
    return extract_year_folder_links(_page("index"))


def _reports(folder_url: str) -> list[tuple[str, str]]:
    links = extract_report_links(_page(folder_url.rsplit("/", 1)[-1]), base_url=folder_url)
    return [(link["title"], link["url"]) for link in links]


def _folder(year: int) -> str:
    return next(url for url in _folders() if f"/{year}-" in url)


def _all_report_urls() -> set[str]:
    return {url for folder in _folders() for _title, url in _reports(folder)}


def test_index_yields_all_18_year_folders_newest_first() -> None:
    folders = _folders()
    assert len(folders) == 18
    assert folders[0].endswith("/2026-budget-implementation-reports")
    assert folders[-1].endswith("/2009-budget-implementation-reports")
    assert all(url.startswith(QUARTERLY_REPORTS_URL + "/") for url in folders)


def test_folders_list_63_unique_downloads() -> None:
    assert len(_all_report_urls()) == 63


@pytest.mark.parametrize(("year", "expected"), [(2026, 2), (2025, 3), (2024, 6)])
def test_year_folder_lists_every_download(year: int, expected: int) -> None:
    assert len(_reports(_folder(year))) == expected


def test_every_report_keeps_its_printed_title() -> None:
    titles = [title for folder in _folders() for title, _url in _reports(folder)]
    assert not [title for title in titles if title.lower() in {"", "download", "view"}]


def test_off_origin_and_nested_links_are_ignored() -> None:
    html = f"""
      <a href="https://evil.example/x/download">Report</a>
      <a href="{QUARTERLY_REPORTS_URL}/2026-reports/deeper">nested</a>
      <a href="{QUARTERLY_REPORTS_URL}/2026-reports?rCH=2#top">2026</a>
    """.encode()
    assert extract_report_links(html, base_url=QUARTERLY_REPORTS_URL) == []
    assert extract_year_folder_links(html) == [f"{QUARTERLY_REPORTS_URL}/2026-reports"]


@pytest.mark.parametrize(
    ("year", "title", "kind", "fiscal_year", "quarter"),
    [
        (2026, "2026 Q1 Budget Implementation Report", "quarterly_bir", 2026, 1),
        (2025, "Reviewed 2O25 THIRD QUARTER MACROECONOMICS", "related_macro", 2025, 3),
        (2024, "2024 CONSOLIDATED BUDGET IMPLIMENTATION", "consolidated_bir", 2024, 4),
        (2024, "2024 (UNITY SCHOOLS)", "specialty_bir", 2024, None),
        (2022, "2O22 Third Quarter", "quarterly_bir", 2022, 3),
        (2020, "2020 Second Quarter and Half Year BIR", "quarterly_bir", 2020, 2),
        # Two quarters printed: do not pick one.
        (2011, "2011 First & Second Quarter", "quarterly_bir", 2011, None),
        (2012, "2012 Budget Implementation Report", "other_quarterly_folder", 2012, None),
    ],
)
def test_labels_come_from_what_the_portal_prints(
    year: int, title: str, kind: str, fiscal_year: int, quarter: int | None
) -> None:
    matches = [item for item in _reports(_folder(year)) if item[0].startswith(title)]
    assert len(matches) == 1
    assert label_report(title=matches[0][0], url=matches[0][1]) == {
        "report_kind": kind,
        "fiscal_year": fiscal_year,
        "quarter": quarter,
    }


@pytest.mark.parametrize(
    ("title", "quarter"),
    [
        ("First to Third Quarter 2027 Budget Implementation Report", None),
        ("1st Quarter 2027 Budget Implementation Report", 1),
        ("Fourth Quarter 2027 Budget Implementation Reports", 4),
    ],
)
def test_likely_future_titles(title: str, quarter: int | None) -> None:
    labels = label_report(title=title, url=f"{QUARTERLY_REPORTS_URL}/x/download")
    assert labels == {"report_kind": "quarterly_bir", "fiscal_year": 2027, "quarter": quarter}


def test_source_stays_proposed_until_a_maintainer_approves_it() -> None:
    entry = next(item for item in SEED_CATALOG if item.url == QUARTERLY_REPORTS_URL)
    assert seed_entry_stays_proposed(entry)


def test_malformed_link_does_not_stop_the_page() -> None:
    good = f"{QUARTERLY_REPORTS_URL}/a/download"
    host = "https://budgetoffice.gov.ng"
    # urllib accepts all but the first. httpx cannot send them, bar the other port.
    bad = [
        "http://[bad",
        f"{host}:abc/a/download",
        f"{host}:99999/a/download",
        f"{host}/a\x01b/download",
        f"{host}/{'a' * 70_000}/download",
    ]
    html = "".join(f'<a href="{url}">Report</a>' for url in [*bad, good])
    links = extract_report_links(html.encode(), base_url=QUARTERLY_REPORTS_URL)
    assert links == [{"url": good, "title": "Report"}]


def test_misspelled_implementation_title_is_a_quarterly_report() -> None:
    labels = label_report(title="Q2 BUDGET IMPLIMENTATION REPORT", url=f"{QUARTERLY_REPORTS_URL}/x")
    assert labels == {"report_kind": "quarterly_bir", "fiscal_year": None, "quarter": 2}


def test_reports_never_reach_the_appropriation_loader() -> None:
    for folder in _folders():
        for title, url in _reports(folder):
            assert not is_budget_appropriation_candidate(title=title, url=url)
    assert adapter_for_source(source_url=QUARTERLY_REPORTS_URL, document_format="pdf") is None


@pytest.fixture
def quarterly_source(db_connection, monkeypatch: pytest.MonkeyPatch) -> SourceRecord:
    def _store(_client, _bucket, data, **_kwargs) -> ArchiveStoreResult:
        digest = sha256(data).hexdigest()
        return ArchiveStoreResult(
            archive_key=f"sha256/{digest}", content_hash=digest, byte_count=len(data), created=True
        )

    monkeypatch.setattr("naijaledger.fetch.capture.store_raw_bytes", _store)
    monkeypatch.setenv("LOADER_PUBLICATION_DELAY_S", "0")
    entry = next(item for item in SEED_CATALOG if item.url == QUARTERLY_REPORTS_URL)
    source = create_source(db_connection, entry)
    return approve_source(db_connection, source.id, approved_by="test")


def _portal(url: str) -> httpx.Response:
    """The portal with every listed file public."""
    if url == QUARTERLY_REPORTS_URL:
        return httpx.Response(200, content=_page("index"), headers={"content-type": "text/html"})
    if url in _folders():
        page = _page(url.rsplit("/", 1)[-1])
        return httpx.Response(200, content=page, headers={"content-type": "text/html"})
    assert url in _all_report_urls(), f"unexpected fetch: {url}"
    pdf = b"%PDF-1.4 " + url.encode()
    return httpx.Response(200, content=pdf, headers={"content-type": "application/pdf"})


def _load(db_connection, source: SourceRecord, handler: Handler = _portal) -> FetchBatchSummary:
    summary = empty_batch_summary()
    transport = httpx.MockTransport(lambda request: handler(str(request.url)))
    with httpx.Client(transport=transport) as client:
        static_fetch_source(
            db_connection,
            source,
            http_client=client,
            minio_client=MagicMock(),
            bucket="test-bucket",
            requested_at=_NOW,
            batch_summary=summary,
        )
    return summary


def _pdf_count(db_connection) -> int:
    query = text("SELECT count(*) FROM documents WHERE format = 'pdf'")
    return db_connection.execute(query).scalar_one()


def test_load_archives_every_listed_pdf_past_the_default_caps(
    db_connection, quarterly_source
) -> None:
    summary = _load(db_connection, quarterly_source)
    assert summary == {"attempted": 81, "succeeded": 81, "failed": 0}  # 18 folders + 63 PDFs
    assert _pdf_count(db_connection) == 63

    row = db_connection.execute(
        text(
            """
            SELECT d.title, d.sha256, d.meta, parent.meta AS parent_meta, fr.ok
            FROM documents d
            JOIN fetch_records fr ON fr.id = d.first_fetch_id
            JOIN documents parent
              ON parent.id::text = d.meta->'discovery'->>'parent_document_id'
            WHERE fr.url LIKE '%/2009-first-quarter-%/download'
            """
        )
    ).one()
    assert row.ok and row.sha256
    assert row.title == "2009 First Quarter Budget Implementation Report"
    assert row.meta["report_kind"] == "quarterly_bir"
    assert (row.meta["fiscal_year"], row.meta["quarter"]) == (2009, 1)
    assert row.meta["discovery"]["kind"] == "budget_office_quarterly_year_page"
    assert row.parent_meta["discovery"]["kind"] == "budget_office_quarterly_index"

    for table in ("budget_lines", "payments"):
        assert db_connection.execute(text(f"SELECT count(*) FROM {table}")).scalar_one() == 0


def test_second_load_fetches_no_pdf_again(db_connection, quarterly_source) -> None:
    _load(db_connection, quarterly_source)
    fetched: list[str] = []

    def spy(url: str) -> httpx.Response:
        fetched.append(url)
        return _portal(url)

    _load(db_connection, quarterly_source, spy)
    assert not [url for url in fetched if url.endswith("/download")]
    assert _pdf_count(db_connection) == 63


def _refused(kind: str) -> httpx.Response:
    return {
        "login_required": httpx.Response(303, headers={"location": _LOGIN}),
        "off_origin": httpx.Response(302, headers={"location": "https://evil.example/a.pdf"}),
        "off_origin: http": httpx.Response(
            302, headers={"location": "http://budgetoffice.gov.ng/a.pdf"}
        ),
        "off_origin: malformed": httpx.Response(302, headers={"location": "http://[bad/"}),
        "http_error: no location": httpx.Response(302),
        "not_pdf": httpx.Response(200, content=b"<html>Please log in</html>"),
        "empty_body": httpx.Response(200, content=b""),
        "http_error": httpx.Response(404, content=b"<html>Not found</html>"),
    }[kind]


@pytest.mark.parametrize(
    "reason",
    [
        "login_required",
        "off_origin",
        "off_origin: http",
        "off_origin: malformed",
        "http_error: no location",
        "not_pdf",
        "empty_body",
        "http_error",
    ],
)
def test_refused_file_is_a_failed_fetch_and_is_retried(
    db_connection, quarterly_source, reason: str
) -> None:
    target = next(url for url in _all_report_urls() if "2023-first-quarter" in url)
    fetched: list[str] = []

    def handler(url: str) -> httpx.Response:
        fetched.append(url)
        return _refused(reason) if url == target else _portal(url)

    summary = _load(db_connection, quarterly_source, handler)
    assert summary == {"attempted": 81, "succeeded": 80, "failed": 1}
    assert _LOGIN not in fetched and "https://evil.example/a.pdf" not in fetched
    record = db_connection.execute(
        text("SELECT ok, error, archive_key FROM fetch_records WHERE url = :url"), {"url": target}
    ).one()
    assert (record.ok, record.archive_key) == (False, None)
    assert record.error.startswith(reason.split(":")[0])

    _load(db_connection, quarterly_source)
    assert _pdf_count(db_connection) == 63


@pytest.mark.parametrize(
    "answer",
    [
        httpx.Response(503),
        httpx.Response(302, headers={"location": "https://budgetoffice.gov.ng/"}),
    ],
    ids=["error", "sent_to_homepage"],
)
def test_failed_year_folder_is_recorded_and_the_rest_continue(
    db_connection, quarterly_source, answer: httpx.Response
) -> None:
    broken = _folder(2024)

    def handler(url: str) -> httpx.Response:
        if url == "https://budgetoffice.gov.ng/":
            return httpx.Response(200, content=b"<html>Home</html>")
        return answer if url == broken else _portal(url)

    summary = _load(db_connection, quarterly_source, handler)
    assert summary["failed"] == 1
    assert _pdf_count(db_connection) == 57


# The portal's crash page arrives as HTTP 200 (seen on every URL on 2026-12-30).
_CRASH = b"""<html><head><title>An Error Occurred: Whoops, looks like something went wrong.</title>
</head><body>The server returned a "500 - Whoops, looks like something went wrong."</body></html>"""


def test_crash_page_on_a_year_folder_is_a_failed_fetch(db_connection, quarterly_source) -> None:
    broken = _folder(2024)

    def handler(url: str) -> httpx.Response:
        return httpx.Response(200, content=_CRASH) if url == broken else _portal(url)

    summary = _load(db_connection, quarterly_source, handler)
    assert summary["failed"] == 1
    query = text("SELECT ok, error, archive_key FROM fetch_records WHERE url = :url")
    assert tuple(db_connection.execute(query, {"url": broken}).one()) == (
        False,
        "portal_error",
        None,
    )
    assert _pdf_count(db_connection) == 57


def test_index_without_year_folders_is_reported_as_a_failure(
    db_connection, quarterly_source
) -> None:
    summary = _load(
        db_connection, quarterly_source, lambda _url: httpx.Response(200, content=_CRASH)
    )
    assert summary == {"attempted": 1, "succeeded": 0, "failed": 1}
    query = text("SELECT error FROM fetch_records WHERE url = :url AND NOT ok")
    assert db_connection.execute(query, {"url": QUARTERLY_REPORTS_URL}).scalar_one() == (
        "no_year_folders"
    )

    _load(db_connection, quarterly_source)
    assert _pdf_count(db_connection) == 63


def test_report_larger_than_25_mib_is_archived(db_connection, quarterly_source) -> None:
    target = next(url for url in _all_report_urls() if "2024-third-quarter" in url)
    size = 25 * 1024 * 1024 + 1

    def handler(url: str) -> httpx.Response:
        if url == target:
            return httpx.Response(200, content=b"%PDF-1.4".ljust(size, b"0"))
        return _portal(url)

    assert _load(db_connection, quarterly_source, handler)["failed"] == 0
    query = text("SELECT byte_count FROM fetch_records WHERE url = :url AND ok")
    assert db_connection.execute(query, {"url": target}).scalar_one() == size
