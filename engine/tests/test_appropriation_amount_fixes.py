"""Spec 0066: federal Appropriation stored-amount fixes."""

from __future__ import annotations

from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.engine import Connection

from naijaledger.anomaly.context import load_rule_context
from naijaledger.documents.service import get_document
from naijaledger.extractions.models import ExtractionCreate, ProvenanceEdgeCreate
from naijaledger.extractions.service import create_extraction, create_provenance_edge
from naijaledger.finance.adapters import BUDGET_OFFICE_URL
from naijaledger.finance.budget_document import classify_appropriation_document
from naijaledger.finance.budget_load import load_budget_lines, upsert_budget_line
from naijaledger.finance.budget_map import (
    NormalizedBudgetLine,
    drilldown_leaf_lines,
    map_docling_dict_to_budget_result,
    map_table_grid_to_budget_result,
    unit_scale_from_amount_header,
)
from naijaledger.finance.normalize_load import load_budget_pdf
from naijaledger.finance.ocds_models import ProvenanceContext
from naijaledger.sources.models import SourceCreate
from naijaledger.sources.service import approve_source, create_source


def test_amount_header_scale_ignores_mda_code_000() -> None:
    assert unit_scale_from_amount_header("AMOUNT") == 1
    assert unit_scale_from_amount_header("ACT AMOUNT") == 1
    grid = [
        ["0220001001", "DEBT MANAGEMENT OFFICE", "2024 APPROPRIATION"],
        ["CODE", "LINE ITEM", "AMOUNT"],
        ["2", "EXPENDITURE", "8,272,658,252,119"],
    ]
    mapped = map_table_grid_to_budget_result(grid, fiscal_year=2024, page=636)
    assert mapped.lines[0].unit_scale == 1
    assert mapped.lines[0].allocated_amount == 827_265_825_211_900
    assert mapped.lines[0].allocated_amount != 827_265_825_211_900_000


def test_thousands_amount_header_still_scales() -> None:
    grid = [
        ["Code", "MDA", "Description", "Amount (₦'000)"],
        ["01", "Works", "Bridges", "100"],
    ]
    mapped = map_table_grid_to_budget_result(grid, fiscal_year=2025)
    assert mapped.lines[0].unit_scale == 1000
    assert mapped.lines[0].allocated_amount == 10_000_000


def test_sample_pages_store_printed_naira_and_line_item() -> None:
    samples = [
        (
            2024,
            636,
            "DEBT MANAGEMENT OFFICE",
            "EXPENDITURE",
            "8,272,658,252,119",
            827_265_825_211_900,
        ),
        (
            2024,
            632,
            "FEDERAL MINISTRY OF FINANCE - HQTRS",
            "TOTAL ALLOCATION",
            "184,210,111,530",
            18_421_011_153_000,
        ),
        (
            2025,
            732,
            "NIGERIAN BULK ELECTRICITY TRADING",
            "TOTAL ALLOCATION",
            "858,693,153,585",
            85_869_315_358_500,
        ),
        (
            2026,
            930,
            "DEBT MANAGEMENT OFFICE",
            "EXPENDITURE",
            "15,812,269,247,310",
            1_581_226_924_731_000,
        ),
        (
            2026,
            32,
            "STATE HOUSE HQTRS",
            "TOTAL ALLOCATION",
            "43,191,309,690",
            4_319_130_969_000,
        ),
    ]
    for year, page, mda, line_item, printed, kobo in samples:
        grid = [
            ["0111001001", mda, f"{year} APPROPRIATION"],
            ["CODE", "LINE ITEM", "AMOUNT"],
            ["2", line_item, printed],
        ]
        mapped = map_table_grid_to_budget_result(grid, fiscal_year=year, page=page)
        assert len(mapped.lines) == 1
        line = mapped.lines[0]
        assert line.allocated_amount == kobo
        assert line.description == line_item
        assert line.agency_name == mda
        assert line.agency_name not in {"EXPENDITURE", "TOTAL ALLOCATION"}
        assert line.amount_header == "AMOUNT"
        assert line.unit_scale == 1
        assert line.status == "active"


def test_docling_continuation_and_second_mda_keep_printed_columns() -> None:
    continuation = [
        ["0220001001", "FEDERAL MINISTRY OF FINANCE - HQTRS", "2024 APPROPRIATION ACT"],
        ["CODE", "", ""],
        ["22020802", "OTHER TRANSPORT EQUIPMENT FUEL COST", "6,000,000"],
        ["", "TOTAL ALLOCATION", "184,210,111,530"],
    ]
    mapped = map_table_grid_to_budget_result(continuation, fiscal_year=2024, page=632)
    total = next(line for line in mapped.lines if line.description == "TOTAL ALLOCATION")
    assert total.allocated_amount == 18_421_011_153_000
    assert total.agency_name == "FEDERAL MINISTRY OF FINANCE - HQTRS"
    assert total.unit_scale == 1

    garbled = [
        ["0220001001", "FEDERAL MINISTRY OF FINANCE - HQTRS", "", "2024 APPROPRIATION ACT"],
        [
            "ERGP7204967",
            "CONDUCT SURVEY TO IDENTIFY IMPEDIMENTS TO HIGH PERFORMANCE.",
            "ONGOING",
            "10,000,000",
        ],
        [
            "0220002001 CODE 2",
            "DEBT MANAGEMENT OFFICE LINE ITEM EXPENDITURE",
            "NEW",
            "AMOUNT 8,272,658,252,119",
        ],
        ["21", "PERSONNEL COST", "NEW", "967,400,842"],
        ["21010101", "SALARY", "NEW", "845,131,167"],
    ]
    dmo = map_table_grid_to_budget_result(garbled, fiscal_year=2024, page=636)
    expenditure = next(line for line in dmo.lines if line.description == "EXPENDITURE")
    assert expenditure.agency_name == "DEBT MANAGEMENT OFFICE"
    assert expenditure.allocated_amount == 827_265_825_211_900
    assert expenditure.row_class == "parent"
    assert all(line.agency_name != "EXPENDITURE" for line in dmo.lines)

    two_mdas = [
        ["0220001001", "FEDERAL MINISTRY OF FINANCE - HQTRS", "", "2025 APPROPRIATION ACT"],
        ["CODE", "LINE ITEM", "", "AMOUNT"],
        ["ERGP7143203", "PURCHASE OF MODERN OFFICE FURNITURE", "ONGOING", "80,000,000"],
        ["0220023001", "NIGERIAN BULK ELECTRICITY TRADING PLC.", "", ""],
        ["CODE", "LINE ITEM", "", "AMOUNT"],
        ["2", "EXPENDITURE", "", "858,693,153,585"],
        ["23", "CAPITAL EXPENDITURE", "", "858,693,153,585"],
        ["", "TOTAL CAPITAL", "", "858,693,153,585"],
        ["", "TOTAL ALLOCATION", "", "858,693,153,585"],
        ["0220023001", "NIGERIAN BULK ELECTRICITY TRADING PLC.", "", ""],
        ["CODE", "PROJECT NAME", "TYPE", "AMOUNT"],
        ["ERGP2023001", "OPERATION COST OF THE PROGRAMME", "ONGOING", "856,004,153,585"],
    ]
    nbet = map_table_grid_to_budget_result(two_mdas, fiscal_year=2025, page=732)
    nbet_total = next(
        line
        for line in nbet.lines
        if line.description == "TOTAL ALLOCATION" and "BULK ELECTRICITY" in line.agency_name
    )
    assert nbet_total.allocated_amount == 85_869_315_358_500
    assert nbet_total.row_class == "total"
    project = next(line for line in nbet.lines if line.code == "ERGP2023001")
    assert project.description == "OPERATION COST OF THE PROGRAMME"
    assert "BULK ELECTRICITY" in project.agency_name
    leaves = drilldown_leaf_lines(
        [line for line in nbet.lines if "BULK ELECTRICITY" in line.agency_name]
    )
    assert all(
        line.description
        not in {"EXPENDITURE", "CAPITAL EXPENDITURE", "TOTAL CAPITAL", "TOTAL ALLOCATION"}
        for line in leaves
    )


def test_continuation_page_keeps_previous_mda_when_header_repeats_parent() -> None:
    docling = {
        "tables": [
            {
                "data": {
                    "grid": [
                        [
                            "0220001001",
                            "FEDERAL MINISTRY OF FINANCE - HQTRS",
                            "",
                            "2024 APPROPRIATION ACT",
                        ],
                        ["ERGP7204967", "CONDUCT SURVEY", "ONGOING", "10,000,000"],
                        [
                            "0220002001 CODE 2",
                            "DEBT MANAGEMENT OFFICE LINE ITEM EXPENDITURE",
                            "NEW",
                            "AMOUNT 8,272,658,252,119",
                        ],
                        ["22020402", "MAINTENANCE OF OFFICE FURNITURE", "", ""],
                    ]
                },
                "prov": [{"page_no": 636}],
            },
            {
                "data": {
                    "grid": [
                        [
                            "0220001001",
                            "FEDERAL MINISTRY OF FINANCE - HQTRS",
                            "2024 APPROPRIATION ACT",
                        ],
                        ["CODE", "", "AMOUNT"],
                        [
                            "22020403",
                            "MAINTENANCE OF OFFICE BUILDING / RESIDENTIAL QTRS",
                            "40,000,000",
                        ],
                        ["", "TOTAL ALLOCATION", "8,272,658,252,119"],
                    ]
                },
                "prov": [{"page_no": 637}],
            },
        ]
    }
    mapped = map_docling_dict_to_budget_result(docling, fiscal_year=2024)
    continued = [line for line in mapped.lines if line.page == 637]
    assert continued
    assert {line.agency_name for line in continued} == {"DEBT MANAGEMENT OFFICE"}
    total = next(line for line in continued if line.description == "TOTAL ALLOCATION")
    assert total.allocated_amount == 827_265_825_211_900
    assert total.source_row_key.endswith("|TOTAL ALLOCATION|0")
    assert "|637|" in total.source_row_key


def test_project_block_maps_project_name() -> None:
    grid = [
        ["0234001001", "NIGERIAN BULK ELECTRICITY TRADING", "2025 APPROPRIATION"],
        ["CODE", "PROJECT NAME", "TYPE", "AMOUNT"],
        ["ERGP2023001", "OPERATION COST OF THE PROGRAMME", "ONGOING", "856,004,153,585"],
    ]
    mapped = map_table_grid_to_budget_result(grid, fiscal_year=2025, page=732)
    assert mapped.lines[0].description == "OPERATION COST OF THE PROGRAMME"
    assert mapped.lines[0].code == "ERGP2023001"
    assert mapped.lines[0].agency_name == "NIGERIAN BULK ELECTRICITY TRADING"


def test_nbet_parent_and_total_rows_are_not_four_extra_amounts() -> None:
    grid = [
        ["0234001001", "NIGERIAN BULK ELECTRICITY TRADING", "2025 APPROPRIATION"],
        ["CODE", "LINE ITEM", "AMOUNT"],
        ["", "EXPENDITURE", "858,693,153,585"],
        ["", "CAPITAL EXPENDITURE", "858,693,153,585"],
        ["", "TOTAL CAPITAL", "858,693,153,585"],
        ["", "TOTAL ALLOCATION", "858,693,153,585"],
        ["ERGP2023001", "OPERATION COST OF THE PROGRAMME", "856,004,153,585"],
    ]
    mapped = map_table_grid_to_budget_result(grid, fiscal_year=2025, page=732)
    classes = {line.description: line.row_class for line in mapped.lines}
    assert classes["EXPENDITURE"] == "parent"
    assert classes["CAPITAL EXPENDITURE"] == "parent"
    assert classes["TOTAL CAPITAL"] == "total"
    assert classes["TOTAL ALLOCATION"] == "total"
    leaves = drilldown_leaf_lines(mapped.lines)
    assert [line.description for line in leaves] == ["OPERATION COST OF THE PROGRAMME"]
    parent_and_total = [line for line in mapped.lines if line.row_class in {"parent", "total"}]
    assert len(parent_and_total) == 4


def test_nested_salary_and_capital_headings_are_parents() -> None:
    grid = [
        ["0220001001", "DEBT MANAGEMENT OFFICE", "2024 APPROPRIATION"],
        ["CODE", "LINE ITEM", "AMOUNT"],
        ["2", "EXPENDITURE", "8,272,658,252,119"],
        ["21", "PERSONNEL COST", "967,400,842"],
        ["2101", "SALARY", "845,131,167"],
        ["210101", "SALARIES AND WAGES", "845,131,167"],
        ["21010101", "SALARY", "845,131,167"],
        ["23", "CAPITAL EXPENDITURE", "1,000"],
        ["2301", "PURCHASE OF FIXED ASSETS", "900"],
        ["230101", "PURCHASE OF FIXED ASSETS - GENERAL", "900"],
        ["23010108", "FURNITURE", "400"],
        ["23010112", "VEHICLE", "300"],
        ["23010114", "PRINTER", "200"],
    ]
    mapped = map_table_grid_to_budget_result(grid, fiscal_year=2024, page=636)
    by_code = {line.printed_code: line for line in mapped.lines}
    assert by_code["210101"].row_class == "parent"
    assert by_code["230101"].row_class == "parent"
    assert by_code["21010101"].row_class == "leaf"
    leaves = drilldown_leaf_lines(mapped.lines)
    leaf_codes = {line.printed_code for line in leaves}
    assert "210101" not in leaf_codes
    assert "230101" not in leaf_codes
    assert "2" not in leaf_codes
    child_sum = sum(
        line.allocated_amount or 0
        for line in mapped.lines
        if line.printed_code in {"23010108", "23010112", "23010114"}
    )
    assert child_sum == by_code["230101"].allocated_amount
    drilldown_sum = sum(line.allocated_amount or 0 for line in leaves)
    parent_plus_children = (by_code["230101"].allocated_amount or 0) + child_sum
    assert drilldown_sum != parent_plus_children


def test_two_mdas_keep_separate_source_row_keys() -> None:
    document_id = uuid4()
    first = map_table_grid_to_budget_result(
        [
            ["0220001001", "DEBT MANAGEMENT OFFICE", "2024 APPROPRIATION"],
            ["CODE", "LINE ITEM", "AMOUNT"],
            ["2", "EXPENDITURE", "8,272,658,252,119"],
        ],
        fiscal_year=2024,
        page=636,
        document_id=document_id,
    )
    second = map_table_grid_to_budget_result(
        [
            ["0111001001", "STATE HOUSE HQTRS", "2024 APPROPRIATION"],
            ["CODE", "LINE ITEM", "AMOUNT"],
            ["2", "EXPENDITURE", "1,000"],
        ],
        fiscal_year=2024,
        page=636,
        document_id=document_id,
    )
    assert first.lines[0].source_row_key != second.lines[0].source_row_key


def test_document_role_prefers_act_and_keeps_comparison_pdfs() -> None:
    assert classify_appropriation_document(title="2025 Appropriation Act") == "authoritative"
    assert classify_appropriation_document(title="2025 Appropriation Act as passed") == "comparison"
    assert (
        classify_appropriation_document(
            fetch_url=(
                "https://budgetoffice.gov.ng/index.php/2026-appropriation-bill-details/"
                "2026-appropriation-bill-details/download"
            )
        )
        == "comparison"
    )
    assert classify_appropriation_document(title="2024 Appropriation Act") == "authoritative"
    assert (
        classify_appropriation_document(title="2026 Appropriation Act details") == "authoritative"
    )
    assert classify_appropriation_document(title="2024 Appropriation Amendment Act") == "comparison"
    assert classify_appropriation_document(title="2023 Appropriation Act") == "comparison"
    assert (
        classify_appropriation_document(title="2025 Appropriation ACT Implementation Guideline")
        == "comparison"
    )
    assert (
        classify_appropriation_document(
            fetch_url=(
                "https://budgetoffice.gov.ng/index.php/"
                "2025-appropriation-act-implementation-guideline/"
                "2025-appropriation-act-implementation-guideline/download"
            )
        )
        == "comparison"
    )
    assert (
        classify_appropriation_document(
            title="download",
            fetch_url=(
                "https://budgetoffice.gov.ng/index.php/"
                "2025-appropriation-act-implementation-guideline/"
                "2025-appropriation-act-implementation-guideline/download"
            ),
        )
        == "comparison"
    )
    assert (
        classify_appropriation_document(
            title="download",
            fetch_url=(
                "https://budgetoffice.gov.ng/index.php/2025-appropriation-act/"
                "2025-appropriation-act/download"
            ),
        )
        == "authoritative"
    )
    assert (
        classify_appropriation_document(
            title="download",
            fetch_url=(
                "https://budgetoffice.gov.ng/index.php/2026-appropriation-act-details/"
                "2026-appropriation-act-details-pdf/download"
            ),
        )
        == "authoritative"
    )
    year_catalog = (
        "https://budgetoffice.gov.ng/index.php/resources/"
        "internal-resources/budget-documents/2025-budget"
    )
    assert (
        classify_appropriation_document(
            title="download",
            fetch_url=(
                "https://budgetoffice.gov.ng/index.php/2025-appropriation-act/"
                "2025-appropriation-act/download"
            ),
            catalog_url=year_catalog,
        )
        == "authoritative"
    )
    assert (
        classify_appropriation_document(
            title="download",
            fetch_url=(
                "https://budgetoffice.gov.ng/index.php/"
                "2025-appropriation-act-implementation-guideline/"
                "2025-appropriation-act-implementation-guideline/download"
            ),
            catalog_url=year_catalog,
        )
        == "comparison"
    )


def _budget_document(
    db_connection: Connection,
    *,
    title: str,
    fetch_url: str,
) -> tuple[object, ProvenanceContext]:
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
            "url": fetch_url,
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
    document = get_document(db_connection, doc_id)
    extraction = create_extraction(
        db_connection,
        ExtractionCreate(
            document_id=document.id,
            method="pdf_table",
            method_version="budget-office-appropriation-3",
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
        page=930,
    )
    return document, provenance


def test_reload_supersedes_leftover_mapper_rows(db_connection: Connection) -> None:
    document, provenance = _budget_document(
        db_connection,
        title="2026 Appropriation Act details",
        fetch_url=(
            "https://budgetoffice.gov.ng/index.php/2026-appropriation-act-details/"
            "2026-appropriation-act-details-pdf/download"
        ),
    )
    leftover = NormalizedBudgetLine(
        fiscal_year=2026,
        agency_name="EXPENDITURE",
        code="SYN-old-v1",
        allocated_amount=1_581_226_924_731_000_000,
        page=930,
    )
    leftover_id = upsert_budget_line(db_connection, leftover, provenance=provenance)
    mapped = map_table_grid_to_budget_result(
        [
            ["0220001001", "DEBT MANAGEMENT OFFICE", "2026 APPROPRIATION"],
            ["CODE", "LINE ITEM", "AMOUNT"],
            ["2", "EXPENDITURE", "15,812,269,247,310"],
        ],
        fiscal_year=2026,
        page=930,
        document_id=document.id,
    )
    loaded = load_budget_lines(
        db_connection,
        mapped.lines,
        provenance=provenance,
        fiscal_year=2026,
    )
    assert loaded["budget_lines_upserted"] == 1
    leftover_meta = db_connection.execute(
        text("SELECT meta FROM budget_lines WHERE id = :id"),
        {"id": leftover_id},
    ).scalar_one()
    assert leftover_meta["status"] == "superseded"
    active = db_connection.execute(
        text(
            """
            SELECT count(*) FROM budget_lines
            WHERE description = 'EXPENDITURE'
              AND allocated_amount = 1581226924731000
              AND meta->>'status' = 'active'
              AND meta->>'document_role' = 'authoritative'
            """
        )
    ).scalar_one()
    assert active == 1
    edges = db_connection.execute(
        text(
            """
            SELECT count(*) FROM provenance_edges
            WHERE subject_type = 'budget_line' AND subject_id = :id
            """
        ),
        {"id": leftover_id},
    ).scalar_one()
    assert edges == 1


def test_first_reload_updates_leftover_that_already_holds_natural_key(
    db_connection: Connection,
) -> None:
    document, provenance = _budget_document(
        db_connection,
        title="2026 Appropriation Act details",
        fetch_url=(
            "https://budgetoffice.gov.ng/index.php/2026-appropriation-act-details/"
            "2026-appropriation-act-details-pdf/download"
        ),
    )
    mapped = map_table_grid_to_budget_result(
        [
            ["0220001001", "DEBT MANAGEMENT OFFICE", "2026 APPROPRIATION"],
            ["CODE", "LINE ITEM", "AMOUNT"],
            ["2", "EXPENDITURE", "15,812,269,247,310"],
        ],
        fiscal_year=2026,
        page=930,
        document_id=document.id,
    )
    leftover = mapped.lines[0].model_copy(
        update={"source_row_key": "", "description": None, "agency_name": "DEBT MANAGEMENT OFFICE"}
    )
    leftover_id = upsert_budget_line(db_connection, leftover, provenance=provenance)
    db_connection.execute(
        text("UPDATE budget_lines SET meta = NULL WHERE id = :id"),
        {"id": leftover_id},
    )
    loaded = load_budget_lines(
        db_connection,
        mapped.lines,
        provenance=provenance,
        fiscal_year=2026,
    )
    assert loaded["budget_line_ids"] == [str(leftover_id)]
    row = db_connection.execute(
        text("SELECT description, meta FROM budget_lines WHERE id = :id"),
        {"id": leftover_id},
    ).one()
    assert row.description == "EXPENDITURE"
    assert row.meta["source_row_key"] == mapped.lines[0].source_row_key
    count = db_connection.execute(text("SELECT count(*) FROM budget_lines")).scalar_one()
    assert count == 1


def test_dual_linked_leftover_becomes_comparison(db_connection: Connection) -> None:
    act, act_prov = _budget_document(
        db_connection,
        title="2025 Appropriation Act",
        fetch_url=(
            "https://budgetoffice.gov.ng/index.php/2025-appropriation-act/"
            "2025-appropriation-act/download"
        ),
    )
    passed, passed_prov = _budget_document(
        db_connection,
        title="2025 Appropriation Act as passed",
        fetch_url=(
            "https://budgetoffice.gov.ng/index.php/2025-appropriation-act-as-passed/"
            "2025-appropriation-act-as-passed/download"
        ),
    )
    leftover = NormalizedBudgetLine(
        fiscal_year=2025,
        agency_name="TOTAL ALLOCATION",
        code="SYN-dual",
        allocated_amount=85_869_315_358_500,
        page=732,
    )
    leftover_id = upsert_budget_line(db_connection, leftover, provenance=act_prov)
    create_provenance_edge(
        db_connection,
        ProvenanceEdgeCreate(
            document_id=passed.id,
            extraction_id=passed_prov.extraction_id,
            method="pdf_table",
            derivation="extracted",
            confidence=1.0,
            page=726,
            subject_type="budget_line",
            subject_id=leftover_id,
        ),
    )
    mapped = map_table_grid_to_budget_result(
        [
            ["0234001001", "NIGERIAN BULK ELECTRICITY TRADING", "2025 APPROPRIATION"],
            ["CODE", "LINE ITEM", "AMOUNT"],
            ["", "TOTAL ALLOCATION", "858,693,153,585"],
        ],
        fiscal_year=2025,
        page=732,
        document_id=act.id,
    )
    load_budget_lines(
        db_connection,
        mapped.lines,
        provenance=act_prov,
        fiscal_year=2025,
    )
    leftover_row = db_connection.execute(
        text("SELECT meta FROM budget_lines WHERE id = :id"),
        {"id": leftover_id},
    ).one()
    assert leftover_row.meta["document_role"] == "comparison"
    assert leftover_row.meta["status"] == "active"
    edges = db_connection.execute(
        text(
            """
            SELECT count(*) FROM provenance_edges
            WHERE subject_type = 'budget_line' AND subject_id = :id
            """
        ),
        {"id": leftover_id},
    ).scalar_one()
    assert edges == 2
    canonical = db_connection.execute(
        text(
            """
            SELECT count(*) FROM budget_lines
            WHERE meta->>'document_role' = 'authoritative'
              AND meta->>'status' = 'active'
            """
        )
    ).scalar_one()
    assert canonical == 1


def test_act_reload_marks_bill_leftovers_comparison(db_connection: Connection) -> None:
    _act, act_prov = _budget_document(
        db_connection,
        title="2026 Appropriation Act details",
        fetch_url=(
            "https://budgetoffice.gov.ng/index.php/2026-appropriation-act-details/"
            "2026-appropriation-act-details-pdf/download"
        ),
    )
    _bill, bill_prov = _budget_document(
        db_connection,
        title="2026 Appropriation Bill details",
        fetch_url=(
            "https://budgetoffice.gov.ng/index.php/2026-appropriation-bill-details/"
            "2026-appropriation-bill-details/download"
        ),
    )
    bill_line = NormalizedBudgetLine(
        fiscal_year=2026,
        agency_name="DEBT MANAGEMENT OFFICE",
        code="2",
        description="TOTAL ALLOCATION",
        allocated_amount=1_591_226_924_731_000,
        page=829,
        document_role="comparison",
    )
    bill_id = upsert_budget_line(db_connection, bill_line, provenance=bill_prov)
    db_connection.execute(
        text("UPDATE budget_lines SET meta = NULL WHERE id = :id"),
        {"id": bill_id},
    )
    mapped = map_table_grid_to_budget_result(
        [
            ["0220001001", "DEBT MANAGEMENT OFFICE", "2026 APPROPRIATION"],
            ["CODE", "LINE ITEM", "AMOUNT"],
            ["2", "TOTAL ALLOCATION", "15,812,269,247,310"],
        ],
        fiscal_year=2026,
        page=930,
        document_id=act_prov.document_id,
    )
    load_budget_lines(
        db_connection,
        mapped.lines,
        provenance=act_prov,
        fiscal_year=2026,
    )
    bill_meta = db_connection.execute(
        text("SELECT meta, allocated_amount FROM budget_lines WHERE id = :id"),
        {"id": bill_id},
    ).one()
    assert bill_meta.meta["document_role"] == "comparison"
    year_set = db_connection.execute(
        text(
            """
            SELECT allocated_amount FROM budget_lines
            WHERE fiscal_year = 2026
              AND meta->>'status' = 'active'
              AND meta->>'document_role' = 'authoritative'
            """
        )
    ).all()
    amounts = {row.allocated_amount for row in year_set}
    assert 1_581_226_924_731_000 in amounts
    assert 1_591_226_924_731_000 not in amounts


def test_superseded_natural_key_does_not_block_canonical_insert(
    db_connection: Connection,
) -> None:
    document, provenance = _budget_document(
        db_connection,
        title="2024 Appropriation Act",
        fetch_url=(
            "https://budgetoffice.gov.ng/index.php/2024-appropriation-act/"
            "2024-appropriation-act/download"
        ),
    )
    mapped = map_table_grid_to_budget_result(
        [
            ["0220001001", "DEBT MANAGEMENT OFFICE", "2024 APPROPRIATION"],
            ["CODE", "LINE ITEM", "AMOUNT"],
            ["2", "EXPENDITURE", "8,272,658,252,119"],
        ],
        fiscal_year=2024,
        page=636,
        document_id=document.id,
    )
    first_id = upsert_budget_line(db_connection, mapped.lines[0], provenance=provenance)
    db_connection.execute(
        text(
            """
            UPDATE budget_lines
            SET meta = jsonb_set(COALESCE(meta, '{}'::jsonb), '{status}', '"superseded"')
            WHERE id = :id
            """
        ),
        {"id": first_id},
    )
    second = mapped.lines[0].model_copy(
        update={"source_row_key": mapped.lines[0].source_row_key + "|reload"}
    )
    second_id = upsert_budget_line(db_connection, second, provenance=provenance)
    assert second_id != first_id
    statuses = {
        str(row.id): row.meta["status"]
        for row in db_connection.execute(
            text("SELECT id, meta FROM budget_lines WHERE code = '2'")
        ).all()
    }
    assert statuses[str(first_id)] == "superseded"
    assert statuses[str(second_id)] == "active"


def test_two_table_636_637_classifies_parent_across_pages(db_connection: Connection) -> None:
    document, _provenance = _budget_document(
        db_connection,
        title="2024 Appropriation Act",
        fetch_url=(
            "https://budgetoffice.gov.ng/index.php/2024-appropriation-act/"
            "2024-appropriation-act/download"
        ),
    )
    docling = {
        "tables": [
            {
                "data": {
                    "grid": [
                        ["0220002001", "DEBT MANAGEMENT OFFICE", "2024 APPROPRIATION ACT"],
                        ["CODE", "LINE ITEM", "AMOUNT"],
                        ["2", "EXPENDITURE", "8,272,658,252,119"],
                        ["21", "PERSONNEL COST", "967,400,842"],
                        ["2101", "SALARY", "845,131,167"],
                        ["210101", "SALARIES AND WAGES", "845,131,167"],
                    ]
                },
                "prov": [{"page_no": 636}],
            },
            {
                "data": {
                    "grid": [
                        ["CODE", "LINE ITEM", "AMOUNT"],
                        ["21010101", "SALARY", "845,131,167"],
                        ["230101", "PURCHASE OF FIXED ASSETS - GENERAL", "900"],
                        ["23010108", "FURNITURE", "400"],
                        ["23010112", "VEHICLE", "300"],
                        ["23010114", "PRINTER", "200"],
                    ]
                },
                "prov": [{"page_no": 637}],
            },
        ]
    }
    loaded = load_budget_pdf(
        db_connection,
        b"%PDF-fixture",
        document_id=document.id,
        method_version="budget-office-appropriation-3",
        fiscal_year=2024,
        max_rows=None,
        docling_override=docling,
    )
    assert loaded["budget_lines_upserted"] >= 8
    rows = db_connection.execute(
        text(
            """
            SELECT description, meta->>'row_class' AS row_class, meta->>'source_row_key' AS key
            FROM budget_lines
            WHERE meta->>'status' = 'active'
            """
        )
    ).all()
    by_desc = {row.description: row.row_class for row in rows}
    assert by_desc["SALARIES AND WAGES"] == "parent"
    assert by_desc["PURCHASE OF FIXED ASSETS - GENERAL"] == "parent"
    salary_leaf = next(
        row for row in rows if row.description == "SALARY" and "|21010101|" in row.key
    )
    assert salary_leaf.row_class == "leaf"
    continued = [row for row in rows if "|637|" in row.key]
    assert continued
    agencies = db_connection.execute(
        text(
            """
            SELECT DISTINCT p.canonical_name
            FROM budget_lines bl
            JOIN parties p ON p.id = bl.agency_id
            WHERE bl.meta->>'status' = 'active'
            """
        )
    ).all()
    assert {row.canonical_name for row in agencies} == {"DEBT MANAGEMENT OFFICE"}


def test_continuation_table_without_title_keeps_previous_mda() -> None:
    docling = {
        "tables": [
            {
                "data": {
                    "grid": [
                        ["0220002001", "DEBT MANAGEMENT OFFICE", "2024 APPROPRIATION ACT"],
                        ["CODE", "LINE ITEM", "AMOUNT"],
                        ["2", "EXPENDITURE", "8,272,658,252,119"],
                        ["22020402", "MAINTENANCE OF OFFICE FURNITURE", "10,000"],
                    ]
                },
                "prov": [{"page_no": 636}],
            },
            {
                "data": {
                    "grid": [
                        ["CODE", "LINE ITEM", "AMOUNT"],
                        ["22020403", "MAINTENANCE OF OFFICE BUILDING", "40,000,000"],
                        ["", "TOTAL ALLOCATION", "8,272,658,252,119"],
                    ]
                },
                "prov": [{"page_no": 637}],
            },
        ]
    }
    mapped = map_docling_dict_to_budget_result(docling, fiscal_year=2024)
    continued = [line for line in mapped.lines if line.page == 637]
    assert continued
    assert {line.agency_name for line in continued} == {"DEBT MANAGEMENT OFFICE"}
    assert all(line.agency_name != "Federal Government of Nigeria" for line in continued)


def test_occurrence_index_counts_across_tables_on_the_same_page() -> None:
    document_id = uuid4()
    docling = {
        "tables": [
            {
                "data": {
                    "grid": [
                        ["0220002001", "DEBT MANAGEMENT OFFICE", "2024 APPROPRIATION ACT"],
                        ["CODE", "LINE ITEM", "AMOUNT"],
                        ["2", "EXPENDITURE", "1,000"],
                    ]
                },
                "prov": [{"page_no": 636}],
            },
            {
                "data": {
                    "grid": [
                        ["0220002001", "DEBT MANAGEMENT OFFICE", "2024 APPROPRIATION ACT"],
                        ["CODE", "LINE ITEM", "AMOUNT"],
                        ["2", "EXPENDITURE", "1,000"],
                    ]
                },
                "prov": [{"page_no": 636}],
            },
        ]
    }
    mapped = map_docling_dict_to_budget_result(docling, fiscal_year=2024, document_id=document_id)
    keys = [line.source_row_key for line in mapped.lines]
    assert len(keys) == 2
    assert keys[0] != keys[1]
    assert keys[0].endswith("|EXPENDITURE|0")
    assert keys[1].endswith("|EXPENDITURE|1")


def test_amendment_act_load_does_not_write_canonical_rows(db_connection: Connection) -> None:
    act, _act_prov = _budget_document(
        db_connection,
        title="2024 Appropriation Act",
        fetch_url=(
            "https://budgetoffice.gov.ng/index.php/2024-appropriation-act/"
            "2024-appropriation-act/download"
        ),
    )
    amendment, _amend_prov = _budget_document(
        db_connection,
        title="2024 Appropriation Amendment Act",
        fetch_url=(
            "https://budgetoffice.gov.ng/index.php/2024-appropriation-amendment-act/"
            "2024-appropriation-amendment-act/download"
        ),
    )
    grid = {
        "tables": [
            {
                "data": {
                    "grid": [
                        ["0220002001", "DEBT MANAGEMENT OFFICE", "2024 APPROPRIATION ACT"],
                        ["CODE", "LINE ITEM", "AMOUNT"],
                        ["2", "EXPENDITURE", "8,272,658,252,119"],
                    ]
                },
                "prov": [{"page_no": 636}],
            }
        ]
    }
    load_budget_pdf(
        db_connection,
        b"%PDF-act",
        document_id=act.id,
        method_version="budget-office-appropriation-3",
        fiscal_year=2024,
        max_rows=None,
        docling_override=grid,
    )
    loaded = load_budget_pdf(
        db_connection,
        b"%PDF-amendment",
        document_id=amendment.id,
        method_version="budget-office-appropriation-3",
        fiscal_year=2024,
        max_rows=None,
        docling_override=grid,
    )
    assert loaded["document_role"] == "comparison"
    canonical = db_connection.execute(
        text(
            """
            SELECT count(*) FROM budget_lines
            WHERE fiscal_year = 2024
              AND meta->>'status' = 'active'
              AND meta->>'document_role' = 'authoritative'
            """
        )
    ).scalar_one()
    comparison = db_connection.execute(
        text(
            """
            SELECT count(*) FROM budget_lines
            WHERE fiscal_year = 2024
              AND meta->>'status' = 'active'
              AND meta->>'document_role' = 'comparison'
            """
        )
    ).scalar_one()
    assert canonical == 1
    assert comparison == 1


def test_implementation_guideline_load_does_not_write_canonical_rows(
    db_connection: Connection,
) -> None:
    act, _act_prov = _budget_document(
        db_connection,
        title="2025 Appropriation Act",
        fetch_url=(
            "https://budgetoffice.gov.ng/index.php/2025-appropriation-act/"
            "2025-appropriation-act/download"
        ),
    )
    guideline, _guide_prov = _budget_document(
        db_connection,
        title="2025 Appropriation ACT Implementation Guideline",
        fetch_url=(
            "https://budgetoffice.gov.ng/index.php/"
            "2025-appropriation-act-implementation-guideline/"
            "2025-appropriation-act-implementation-guideline/download"
        ),
    )
    grid = {
        "tables": [
            {
                "data": {
                    "grid": [
                        ["0234001001", "NIGERIAN BULK ELECTRICITY TRADING", "2025 APPROPRIATION"],
                        ["CODE", "LINE ITEM", "AMOUNT"],
                        ["2", "TOTAL ALLOCATION", "858,693,153,585"],
                    ]
                },
                "prov": [{"page_no": 732}],
            }
        ]
    }
    load_budget_pdf(
        db_connection,
        b"%PDF-act-2025",
        document_id=act.id,
        method_version="budget-office-appropriation-3",
        fiscal_year=2025,
        max_rows=None,
        docling_override=grid,
    )
    loaded = load_budget_pdf(
        db_connection,
        b"%PDF-guideline-2025",
        document_id=guideline.id,
        method_version="budget-office-appropriation-3",
        fiscal_year=2025,
        max_rows=None,
        docling_override=grid,
    )
    assert loaded["document_role"] == "comparison"
    canonical = db_connection.execute(
        text(
            """
            SELECT count(*) FROM budget_lines
            WHERE fiscal_year = 2025
              AND meta->>'status' = 'active'
              AND meta->>'document_role' = 'authoritative'
            """
        )
    ).scalar_one()
    comparison = db_connection.execute(
        text(
            """
            SELECT count(*) FROM budget_lines
            WHERE fiscal_year = 2025
              AND meta->>'status' = 'active'
              AND meta->>'document_role' = 'comparison'
            """
        )
    ).scalar_one()
    assert canonical == 1
    assert comparison == 1


def test_empty_remap_does_not_supersede_leftovers(db_connection: Connection) -> None:
    document, provenance = _budget_document(
        db_connection,
        title="2026 Appropriation Act details",
        fetch_url=(
            "https://budgetoffice.gov.ng/index.php/2026-appropriation-act-details/"
            "2026-appropriation-act-details-pdf/download"
        ),
    )
    mapped = map_table_grid_to_budget_result(
        [
            ["0220001001", "DEBT MANAGEMENT OFFICE", "2026 APPROPRIATION"],
            ["CODE", "LINE ITEM", "AMOUNT"],
            ["2", "EXPENDITURE", "15,812,269,247,310"],
        ],
        fiscal_year=2026,
        page=930,
        document_id=document.id,
    )
    load_budget_lines(
        db_connection,
        mapped.lines,
        provenance=provenance,
        fiscal_year=2026,
    )
    skipped = load_budget_lines(
        db_connection,
        [],
        provenance=provenance,
        fiscal_year=2026,
    )
    assert skipped["reload_skipped"] is True
    assert skipped["budget_lines_superseded"] == 0
    active = db_connection.execute(
        text(
            """
            SELECT count(*) FROM budget_lines
            WHERE meta->>'status' = 'active'
              AND meta->>'document_role' = 'authoritative'
            """
        )
    ).scalar_one()
    assert active == 1


def test_anomaly_corpus_reads_canonical_budget_lines(db_connection: Connection) -> None:
    document, provenance = _budget_document(
        db_connection,
        title="2026 Appropriation Act details",
        fetch_url=(
            "https://budgetoffice.gov.ng/index.php/2026-appropriation-act-details/"
            "2026-appropriation-act-details-pdf/download"
        ),
    )
    mapped = map_table_grid_to_budget_result(
        [
            ["0220001001", "DEBT MANAGEMENT OFFICE", "2026 APPROPRIATION"],
            ["CODE", "LINE ITEM", "AMOUNT"],
            ["2", "EXPENDITURE", "15,812,269,247,310"],
        ],
        fiscal_year=2026,
        page=930,
        document_id=document.id,
    )
    load_budget_lines(
        db_connection,
        mapped.lines,
        provenance=provenance,
        fiscal_year=2026,
    )
    leftover = NormalizedBudgetLine(
        fiscal_year=2026,
        agency_name="EXPENDITURE",
        code="SYN-anomaly-left",
        allocated_amount=1,
        page=930,
        status="superseded",
        document_role="authoritative",
    )
    upsert_budget_line(db_connection, leftover, provenance=provenance)
    comparison = NormalizedBudgetLine(
        fiscal_year=2026,
        agency_name="DEBT MANAGEMENT OFFICE",
        code="BILL-2",
        allocated_amount=2,
        page=829,
        status="active",
        document_role="comparison",
    )
    upsert_budget_line(db_connection, comparison, provenance=provenance)
    context = load_rule_context(db_connection)
    codes = {row["code"] for row in context.budget_lines}
    assert "2" in codes
    assert "SYN-anomaly-left" not in codes
    assert "BILL-2" not in codes
