"""Tests for appropriation → budget_lines mapping and load (spec 0037)."""

from __future__ import annotations

from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.engine import Connection

from naijaledger.documents.service import get_document
from naijaledger.extractions.models import ExtractionCreate
from naijaledger.extractions.service import create_extraction
from naijaledger.finance.adapters import BUDGET_OFFICE_URL, adapter_for_source
from naijaledger.finance.budget_load import upsert_budget_line
from naijaledger.finance.budget_map import (
    NormalizedBudgetLine,
    infer_fiscal_year,
    map_docling_dict_to_budget_lines,
    map_docling_dict_to_budget_result,
    map_table_grid_to_budget_lines,
    map_table_grid_to_budget_result,
    parse_budget_amount_cell,
    parse_budget_amount_figures,
)
from naijaledger.finance.normalize_load import run_normalize_load_for_document
from naijaledger.finance.ocds_models import ProvenanceContext
from naijaledger.sources.models import SourceCreate
from naijaledger.sources.service import approve_source, create_source


def test_map_table_grid_and_amount_kobo() -> None:
    grid = [
        ["Code", "MDA", "Description", "Amount"],
        ["0220001", "Ministry of Works", "Road maintenance", "1,000,000.00"],
        ["0220002", "Ministry of Health", "Primary care", "250000"],
    ]
    lines = map_table_grid_to_budget_lines(grid, fiscal_year=2025)
    assert len(lines) == 2
    assert lines[0].code == "0220001"
    assert lines[0].agency_name == "Ministry of Works"
    assert lines[0].allocated_amount == 100_000_000
    assert lines[1].allocated_amount == 25_000_000


def test_repeated_identical_amount_tokens_keep_the_stated_figure() -> None:
    # Page 267 of the 2026 bill details states 1,151,758,571. Docling joined
    # that same figure twice. The joined integer is not the source amount.
    amount, reason = parse_budget_amount_cell("1,151,758,571 1,151,758,571")
    assert reason is None
    assert amount == 115_175_857_100
    assert amount != 1_151_758_571_115_175_857_100

    grid = [
        ["Code", "MDA", "Description", "Amount"],
        [
            "210201 21020102",
            "Foreign Mission : Lome",
            "ALLOWANCES FOREIGN SERVICE",
            "1,151,758,571 1,151,758,571",
        ],
        [
            "21020212",
            "Foreign Mission : Lome",
            "EMPLOYEES' COMPENSATION SCHEME (ECS)",
            "11,517,586",
        ],
    ]
    mapped = map_table_grid_to_budget_result(grid, fiscal_year=2026)
    assert mapped.skipped == []
    assert len(mapped.lines) == 2
    assert mapped.lines[0].allocated_amount == 115_175_857_100
    assert mapped.lines[1].allocated_amount == 1_151_758_600


def test_different_amount_tokens_are_split_and_later_rows_still_map() -> None:
    grid = [
        ["Code", "MDA", "Description", "Amount"],
        ["01", "Works", "Bridges", "1,000 2,000"],
        ["02", "Works", "Roads", "500"],
    ]
    mapped = map_table_grid_to_budget_result(grid, fiscal_year=2026, page=4)
    assert mapped.skipped == []
    assert [line.allocated_amount for line in mapped.lines] == [100_000, 200_000, 50_000]
    assert mapped.lines[2].code == "02"
    assert mapped.lines[0].code != mapped.lines[1].code


def test_header_row_after_mda_title_maps_printed_columns() -> None:
    grid = [
        ["0111001001", "STATE HOUSE - HQTRS", "2024 APPROPRIATION"],
        ["CODE", "LINE ITEM", "ACT AMOUNT"],
        ["22020302", "BOOKS", "66,719,333 6,427,173"],
        ["22020303", "NEWSPAPERS", "21,296,484"],
    ]
    mapped = map_table_grid_to_budget_result(grid, fiscal_year=2024, page=32)
    assert mapped.skipped == []
    assert {line.agency_name for line in mapped.lines} == {"STATE HOUSE - HQTRS"}
    assert [line.allocated_amount for line in mapped.lines] == [
        6_671_933_300,
        642_717_300,
        2_129_648_400,
    ]
    assert mapped.lines[2].code == "22020303"
    assert mapped.lines[2].description == "NEWSPAPERS"


def test_heading_amount_cell_invents_no_figure() -> None:
    figures, reason = parse_budget_amount_figures("ACT AMOUNT")
    assert figures == []
    assert reason == "amount_heading"
    grid = [
        ["CODE", "LINE ITEM", "ACT AMOUNT"],
        ["", "", "ACT AMOUNT"],
        ["22020303", "NEWSPAPERS", "21,296,484"],
    ]
    mapped = map_table_grid_to_budget_result(grid, fiscal_year=2024, page=32)
    assert len(mapped.skipped) == 1
    assert mapped.skipped[0].reason == "amount_heading"
    assert mapped.skipped[0].raw_amount == "ACT AMOUNT"
    assert len(mapped.lines) == 1
    assert mapped.lines[0].allocated_amount == 2_129_648_400


def test_status_or_header_word_keeps_the_printed_figure() -> None:
    ongoing, ongoing_reason = parse_budget_amount_cell("ONGOING 330,800,332")
    assert ongoing_reason is None
    assert ongoing == 33_080_033_200
    headed, headed_reason = parse_budget_amount_cell("AMOUNT 23,733,096")
    assert headed_reason is None
    assert headed == 2_373_309_600
    bracketed, bracket_reason = parse_budget_amount_cell("120,000,000]")
    assert bracket_reason is None
    assert bracketed == 12_000_000_000


def test_two_codes_pair_with_two_printed_figures() -> None:
    grid = [
        ["CODE", "LINE ITEM", "TYPE", "ACT AMOUNT"],
        [
            "ERGP26132760 ERGP27101865",
            "GYMNASIUM RENOVATION",
            "ONGOING ONGOING",
            "24,773,412 328,503,624",
        ],
    ]
    mapped = map_table_grid_to_budget_result(grid, fiscal_year=2024, page=33)
    assert mapped.skipped == []
    assert [line.code for line in mapped.lines] == ["ERGP26132760", "ERGP27101865"]
    assert [line.allocated_amount for line in mapped.lines] == [2_477_341_200, 32_850_362_400]


def test_bill_details_number_column_is_not_stored_as_the_office() -> None:
    grid = [
        [
            "NO",
            "CODE",
            "MDA",
            "PERSONNEL",
            "OVERHEAD",
            "CAPITAL",
            "RETAINED INDEPENDENT REVENUE",
            "AID & GRANT FUNDED",
            "TOTAL ALLOCATION",
        ],
        [
            "1",
            "0513001001 NATIONAL SPORTS COMMISSION HQTRS",
            "0",
            "17,953,030,287",
            "0",
            "185,649,938,565",
            "0",
            "0",
            "203,602,968,852",
        ],
        [
            "0119003001 4",
            "FOREIGN SERVICE ACADEMY (FSA)",
            "0",
            "0",
            "172,675,442",
            "376,280,548",
            "0",
            "0",
            "548,955,990",
        ],
        ["9", "220201", "0", "100", "0", "0", "0", "100"],
    ]
    mapped = map_table_grid_to_budget_result(grid, fiscal_year=2026, page=1567)
    assert mapped.lines[0].agency_name == "NATIONAL SPORTS COMMISSION HQTRS"
    assert mapped.lines[0].code == "0513001001"
    assert mapped.lines[0].allocated_amount == 20_360_296_885_200
    assert mapped.lines[1].agency_name == "FOREIGN SERVICE ACADEMY (FSA)"
    assert mapped.lines[1].code == "0119003001"
    assert mapped.lines[1].allocated_amount == 54_895_599_000
    assert mapped.lines[2].agency_name == "0"
    assert mapped.lines[2].code == "220201"


def test_act_title_row_is_the_office_and_line_description_is_not() -> None:
    grid = [
        ["0111001001", "CODE OF CONDUCT BUREAU", "2024 APPROPRIATION"],
        ["CODE", "LINE ITEM", "ACT AMOUNT"],
        ["22020101", "SALARIES AND WAGES", "1,000"],
        ["ERGP26132760 ERGP27101865", "OFFICE STATIONERIES / COMPUTER CONSUMABLES", "1,000 2,000"],
    ]
    mapped = map_table_grid_to_budget_result(grid, fiscal_year=2024, page=32)
    assert mapped.lines[0].agency_name == "CODE OF CONDUCT BUREAU"
    assert mapped.lines[0].code == "22020101"
    assert mapped.lines[0].description == "SALARIES AND WAGES"
    assert {line.agency_name for line in mapped.lines} == {"CODE OF CONDUCT BUREAU"}
    assert [line.code for line in mapped.lines[1:]] == ["ERGP26132760", "ERGP27101865"]


def test_two_act_titles_keep_distinct_offices_and_amounts() -> None:
    docling = {
        "tables": [
            {
                "data": {
                    "grid": [
                        ["0111001001", "STATE HOUSE - HQTRS", "2024 APPROPRIATION"],
                        ["CODE", "LINE ITEM", "ACT AMOUNT"],
                        ["22020101", "SALARIES AND WAGES", "1,000"],
                        ["22020302", "BOOKS", "100 200"],
                    ]
                },
                "prov": [{"page_no": 32}],
            },
            {
                "data": {
                    "grid": [
                        ["0111001001", "CODE OF CONDUCT BUREAU", "2024 APPROPRIATION"],
                        ["CODE", "LINE ITEM", "ACT AMOUNT"],
                        ["22020101", "SALARIES AND WAGES", "3,000"],
                        ["22020302", "BOOKS", "100 200"],
                    ]
                },
                "prov": [{"page_no": 33}],
            },
        ]
    }
    mapped = map_docling_dict_to_budget_result(docling, fiscal_year=2024)
    by_office = {line.agency_name: line for line in mapped.lines if line.code == "22020101"}
    assert by_office["STATE HOUSE - HQTRS"].allocated_amount == 100_000
    assert by_office["CODE OF CONDUCT BUREAU"].allocated_amount == 300_000
    books = [line for line in mapped.lines if line.description == "BOOKS"]
    assert len(books) == 4
    assert {line.agency_name for line in books} == {
        "STATE HOUSE - HQTRS",
        "CODE OF CONDUCT BUREAU",
    }
    assert len({line.code for line in books}) == 4


def test_numeric_mda_cell_does_not_take_the_line_description() -> None:
    grid = [
        ["CODE", "MDA", "LINE ITEM", "ACT AMOUNT"],
        ["22020101", "0", "SALARIES AND WAGES", "1,000"],
    ]
    mapped = map_table_grid_to_budget_result(grid, fiscal_year=2024, page=32)
    assert mapped.lines[0].agency_name == "0"
    assert mapped.lines[0].code == "22020101"
    assert mapped.lines[0].description == "SALARIES AND WAGES"


def test_bracketed_printed_figure_is_stored() -> None:
    amount, reason = parse_budget_amount_cell("[120,000,000]")
    assert reason is None
    assert amount == 12_000_000_000
    braced, brace_reason = parse_budget_amount_cell("120,000,000}")
    assert brace_reason is None
    assert braced == 12_000_000_000


def test_unconfirmed_digit_cell_stays_unreadable() -> None:
    figures, reason = parse_budget_amount_figures("},114,245")
    assert figures == []
    assert reason == "amount_unreadable"


def test_amount_outside_bigint_is_skipped() -> None:
    amount, reason = parse_budget_amount_cell("92233720368547759")
    assert amount is None
    assert reason == "amount_out_of_range"


def test_thousands_header_scales_amount() -> None:
    grid = [
        ["Code", "MDA", "Description", "Amount (₦'000)"],
        ["01", "Works", "Bridges", "100"],
    ]
    lines = map_table_grid_to_budget_lines(grid, fiscal_year=2025)
    assert lines[0].allocated_amount == 10_000_000  # 100 * 1000 naira → kobo


def test_stable_synthetic_code_without_code_column() -> None:
    grid = [
        ["MDA", "Description", "Amount"],
        ["Works", "Bridges", "1000"],
    ]
    first = map_table_grid_to_budget_lines(grid, fiscal_year=2025)
    second = map_table_grid_to_budget_lines(grid, fiscal_year=2025)
    assert first[0].code.startswith("SYN-")
    assert first[0].code == second[0].code


def test_infer_fiscal_year() -> None:
    assert infer_fiscal_year("Appropriation Act 2025") == 2025
    assert infer_fiscal_year("no-year") is None


def test_map_docling_dict_tables() -> None:
    docling = {
        "tables": [
            {
                "data": {
                    "grid": [
                        [{"text": "Code"}, {"text": "Agency"}, {"text": "Amount"}],
                        [{"text": "01"}, {"text": "Finance"}, {"text": "5000"}],
                    ]
                },
                "prov": [{"page_no": 2}],
            }
        ]
    }
    lines = map_docling_dict_to_budget_lines(docling, fiscal_year=2024)
    assert len(lines) == 1
    assert lines[0].code == "01"
    assert lines[0].page == 2
    assert lines[0].allocated_amount == 500_000


def test_adapter_matches_budget_office_pdf() -> None:
    adapter = adapter_for_source(source_url=BUDGET_OFFICE_URL, document_format="pdf")
    assert adapter is not None
    assert adapter.load_kind == "budget"
    assert adapter.adapter_id == "budget-office-appropriation"


def _budget_source_and_pdf(db_connection: Connection, *, title: str = "Appropriation Act 2025"):
    existing = db_connection.execute(
        text("SELECT id FROM sources WHERE url = :url"),
        {"url": BUDGET_OFFICE_URL},
    ).first()
    if existing is None:
        source = create_source(
            db_connection,
            SourceCreate(
                name="Budget Office of the Federation — Budget Documents",
                jurisdiction="federal",
                category="budget",
                url=BUDGET_OFFICE_URL,
                fetch_method="http",
                format="html",
                added_by="test",
            ),
        )
        approve_source(db_connection, source.id, approved_by="human:test")
        source_id = source.id
    else:
        source_id = existing.id

    content_hash = uuid4().hex + uuid4().hex
    fetch_id = db_connection.execute(
        text(
            """
            INSERT INTO fetch_records (
                source_id, url, requested_at, status_code, ok, sha256, archive_key
            ) VALUES (
                :source_id, :url, now(), 200, true, :sha, :key
            )
            RETURNING id
            """
        ),
        {
            "source_id": source_id,
            "url": BUDGET_OFFICE_URL,
            "sha": content_hash,
            "key": f"sha256/{content_hash}",
        },
    ).scalar_one()
    doc_id = db_connection.execute(
        text(
            """
            INSERT INTO documents (
                source_id, first_fetch_id, sha256, format, archive_key, title
            ) VALUES (
                :source_id, :fetch_id, :sha, 'pdf', :key, :title
            )
            RETURNING id
            """
        ),
        {
            "source_id": source_id,
            "fetch_id": fetch_id,
            "sha": content_hash,
            "key": f"sha256/{content_hash}",
            "title": title,
        },
    ).scalar_one()
    return source_id, get_document(db_connection, doc_id)


def test_upsert_budget_line_idempotent(db_connection: Connection) -> None:
    _source_id, document = _budget_source_and_pdf(db_connection)
    extraction = create_extraction(
        db_connection,
        ExtractionCreate(
            document_id=document.id,
            method="pdf_table",
            method_version="test",
            derivation="extracted",
            confidence=1.0,
            ok=True,
            payload={},
            content_type="application/pdf",
            content_type_conf=1.0,
            status="parsed",
        ),
    )
    line = NormalizedBudgetLine(
        fiscal_year=2025,
        agency_name="Test Budget Agency",
        code="TB-1",
        description="Pilot line",
        allocated_amount=10_000,
    )
    provenance = ProvenanceContext(
        document_id=document.id,
        extraction_id=extraction.id,
        method="pdf_table",
        derivation="extracted",
        confidence=1.0,
    )
    first = upsert_budget_line(db_connection, line, provenance=provenance)
    second = upsert_budget_line(db_connection, line, provenance=provenance)
    assert first == second
    count = db_connection.execute(
        text("SELECT count(*) FROM budget_lines WHERE code = 'TB-1'")
    ).scalar_one()
    assert count == 1
    edges = db_connection.execute(
        text(
            """
            SELECT count(*) FROM provenance_edges
            WHERE subject_type = 'budget_line' AND subject_id = :id
            """
        ),
        {"id": first},
    ).scalar_one()
    assert edges == 1


def test_reload_updates_number_column_office_on_the_existing_row(
    db_connection: Connection,
) -> None:
    _source_id, document = _budget_source_and_pdf(db_connection)
    extraction = create_extraction(
        db_connection,
        ExtractionCreate(
            document_id=document.id,
            method="pdf_table",
            method_version="test",
            derivation="extracted",
            confidence=1.0,
            ok=True,
            payload={},
            content_type="application/pdf",
            content_type_conf=1.0,
            status="parsed",
        ),
    )
    provenance = ProvenanceContext(
        document_id=document.id,
        extraction_id=extraction.id,
        method="pdf_table",
        derivation="extracted",
        confidence=1.0,
        page=1567,
    )
    old = NormalizedBudgetLine(
        fiscal_year=2026,
        agency_name="0",
        code="0513001001 NATIONAL SPORTS COMMISSION HQTRS",
        allocated_amount=20_360_296_885_200,
        page=1567,
    )
    old_id = upsert_budget_line(db_connection, old, provenance=provenance)
    second_extraction = create_extraction(
        db_connection,
        ExtractionCreate(
            document_id=document.id,
            method="pdf_table",
            method_version="test-2",
            derivation="extracted",
            confidence=1.0,
            ok=True,
            payload={},
            content_type="application/pdf",
            content_type_conf=1.0,
            status="parsed",
        ),
    )
    upsert_budget_line(
        db_connection,
        old,
        provenance=ProvenanceContext(
            document_id=document.id,
            extraction_id=second_extraction.id,
            method="pdf_table",
            derivation="extracted",
            confidence=1.0,
            page=1567,
        ),
    )
    corrected = NormalizedBudgetLine(
        fiscal_year=2026,
        agency_name="NATIONAL SPORTS COMMISSION HQTRS",
        code="0513001001",
        allocated_amount=20_360_296_885_200,
        page=1567,
    )
    new_id = upsert_budget_line(db_connection, corrected, provenance=provenance)
    assert new_id == old_id
    row = db_connection.execute(
        text(
            """
            SELECT p.canonical_name, bl.code
            FROM budget_lines bl
            JOIN parties p ON p.id = bl.agency_id
            WHERE bl.id = :id
            """
        ),
        {"id": old_id},
    ).one()
    assert row.canonical_name == "NATIONAL SPORTS COMMISSION HQTRS"
    assert row.code == "0513001001"
    count = db_connection.execute(text("SELECT count(*) FROM budget_lines")).scalar_one()
    assert count == 1


def test_reload_leaves_a_shifted_office_when_the_corrected_key_is_taken(
    db_connection: Connection,
) -> None:
    _source_id, document = _budget_source_and_pdf(db_connection)
    extraction = create_extraction(
        db_connection,
        ExtractionCreate(
            document_id=document.id,
            method="pdf_table",
            method_version="test",
            derivation="extracted",
            confidence=1.0,
            ok=True,
            payload={},
            content_type="application/pdf",
            content_type_conf=1.0,
            status="parsed",
        ),
    )
    provenance = ProvenanceContext(
        document_id=document.id,
        extraction_id=extraction.id,
        method="pdf_table",
        derivation="extracted",
        confidence=1.0,
        page=1567,
    )
    shifted = NormalizedBudgetLine(
        fiscal_year=2026,
        agency_name="0",
        code="0513001001 NATIONAL SPORTS COMMISSION HQTRS",
        allocated_amount=20_360_296_885_200,
        page=1567,
    )
    taken = NormalizedBudgetLine(
        fiscal_year=2026,
        agency_name="NATIONAL SPORTS COMMISSION HQTRS",
        code="0513001001",
        allocated_amount=20_360_296_885_200,
        page=1567,
    )
    shifted_id = upsert_budget_line(db_connection, shifted, provenance=provenance)
    taken_id = upsert_budget_line(db_connection, taken)
    corrected = upsert_budget_line(db_connection, taken, provenance=provenance)
    assert corrected == shifted_id
    assert taken_id != shifted_id
    rows = db_connection.execute(
        text(
            """
            SELECT bl.id, p.canonical_name, bl.code
            FROM budget_lines bl
            JOIN parties p ON p.id = bl.agency_id
            ORDER BY p.canonical_name, bl.code
            """
        )
    ).all()
    assert len(rows) == 2
    by_id = {str(row.id): row for row in rows}
    assert by_id[str(shifted_id)].canonical_name == "0"
    assert by_id[str(shifted_id)].code == "0513001001 NATIONAL SPORTS COMMISSION HQTRS"
    assert by_id[str(taken_id)].canonical_name == "NATIONAL SPORTS COMMISSION HQTRS"
    assert by_id[str(taken_id)].code == "0513001001"


def test_normalize_load_budget_above_old_size_gate_still_loads(
    db_connection: Connection,
) -> None:
    _source_id, document = _budget_source_and_pdf(db_connection)
    docling = {
        "tables": [
            {
                "data": {
                    "grid": [
                        [
                            {"text": "Code"},
                            {"text": "MDA"},
                            {"text": "Description"},
                            {"text": "Amount"},
                        ],
                        [
                            {"text": "3001"},
                            {"text": "Works"},
                            {"text": "Large act line"},
                            {"text": "2500"},
                        ],
                    ]
                },
                "prov": [{"page_no": 1}],
            }
        ]
    }
    result = run_normalize_load_for_document(
        db_connection,
        document.id,
        minio_client=None,  # type: ignore[arg-type]
        bucket="unused",
        data_override=b"%PDF-1.4 " + (b"x" * 25_000_001),
        docling_override=docling,
        fiscal_year_override=2025,
    )
    assert result["skipped"] is False
    assert result["budget_lines_upserted"] == 1
    row = db_connection.execute(
        text("SELECT allocated_amount FROM budget_lines WHERE code = '3001'")
    ).first()
    assert row is not None
    assert row.allocated_amount == 250_000


def test_normalize_load_budget_conversion_failure_skips(
    db_connection: Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _source_id, document = _budget_source_and_pdf(db_connection)

    def fail_convert(_data: bytes) -> dict[str, object]:
        raise RuntimeError("docling could not open the pdf")

    monkeypatch.setattr(
        "naijaledger.finance.normalize_load.convert_budget_pdf",
        fail_convert,
    )
    result = run_normalize_load_for_document(
        db_connection,
        document.id,
        minio_client=None,  # type: ignore[arg-type]
        bucket="unused",
        data_override=b"%PDF-1.4 broken",
        fiscal_year_override=2025,
    )
    assert result["skipped"] is True
    assert result["reason"] == "pdf_processing_failed"
    assert result["error"] == "docling could not open the pdf"


def test_normalize_load_budget_with_docling_override(db_connection: Connection) -> None:
    _source_id, document = _budget_source_and_pdf(db_connection)
    docling = {
        "tables": [
            {
                "data": {
                    "grid": [
                        [
                            {"text": "Code"},
                            {"text": "MDA"},
                            {"text": "Description"},
                            {"text": "Amount"},
                        ],
                        [
                            {"text": "1001"},
                            {"text": "Works"},
                            {"text": "Bridges"},
                            {"text": "1000"},
                        ],
                    ]
                },
                "prov": [{"page_no": 1}],
            }
        ]
    }
    result = run_normalize_load_for_document(
        db_connection,
        document.id,
        minio_client=None,  # type: ignore[arg-type]
        bucket="unused",
        data_override=b"%PDF-1.4 tiny",
        docling_override=docling,
        fiscal_year_override=2025,
        max_rows=10,
    )
    assert result["skipped"] is False
    assert result["budget_lines_upserted"] == 1
    row = db_connection.execute(
        text("SELECT code, allocated_amount FROM budget_lines WHERE code = '1001'")
    ).first()
    assert row is not None
    assert row.allocated_amount == 100_000


def test_normalize_load_skips_unreadable_amount_and_loads_the_next_row(
    db_connection: Connection,
) -> None:
    _source_id, document = _budget_source_and_pdf(db_connection)
    docling = {
        "tables": [
            {
                "data": {
                    "grid": [
                        [
                            {"text": "Code"},
                            {"text": "MDA"},
                            {"text": "Description"},
                            {"text": "Amount"},
                        ],
                        [
                            {"text": "2001"},
                            {"text": "Works"},
                            {"text": "Joined figures"},
                            {"text": "1,000 2,000"},
                        ],
                        [
                            {"text": "2002"},
                            {"text": "Works"},
                            {"text": "Readable figure"},
                            {"text": "1,151,758,571 1,151,758,571"},
                        ],
                    ]
                },
                "prov": [{"page_no": 267}],
            }
        ]
    }
    result = run_normalize_load_for_document(
        db_connection,
        document.id,
        minio_client=None,  # type: ignore[arg-type]
        bucket="unused",
        data_override=b"%PDF-1.4 tiny",
        docling_override=docling,
        fiscal_year_override=2026,
        max_rows=10,
    )
    assert result["skipped"] is False
    assert result["budget_lines_upserted"] == 3
    assert result["budget_lines_skipped"] == 0
    loaded = db_connection.execute(
        text("SELECT allocated_amount FROM budget_lines WHERE code = '2002'")
    ).scalar_one()
    assert loaded == 115_175_857_100
    split_amounts = (
        db_connection.execute(
            text(
                "SELECT allocated_amount FROM budget_lines "
                "WHERE description = 'Joined figures' ORDER BY allocated_amount"
            )
        )
        .scalars()
        .all()
    )
    assert list(split_amounts) == [100_000, 200_000]
    payload = db_connection.execute(
        text("SELECT payload FROM extractions WHERE id = :id"),
        {"id": result["extraction_id"]},
    ).scalar_one()
    assert payload["skipped_rows"] == []
    assert map_docling_dict_to_budget_result(docling, fiscal_year=2026).lines[0].page == 267
