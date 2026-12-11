from pathlib import Path

from sqlalchemy import text

from naijaledger.finance.adamawa_projects_fetch import (
    build_combined_projects_html,
    extract_card_html_chunks,
    extract_page_ocids,
    projects_page_url,
)
from naijaledger.finance.adapters import (
    ADAMAWA_URL,
    ANAMBRA_URL,
    BENUE_URL,
    EKITI_URL,
    KOGI_URL,
    OSUN_URL,
    SOKOTO_URL,
    adapter_for_source,
)
from naijaledger.finance.html_portal import (
    adamawa_html_to_ocds_package,
    anambra_html_to_ocds_package,
    benue_html_to_ocds_package,
    ekiti_html_to_ocds_package,
    kogi_html_to_ocds_package,
    osun_html_to_ocds_package,
    parse_naira_amount,
    parse_portal_date,
    sokoto_html_to_ocds_package,
)
from naijaledger.finance.normalize_load import run_normalize_load_for_document
from naijaledger.finance.ocds import normalize_ocds_document
from naijaledger.finance.ocds_load import _upsert_party, load_normalized_release
from naijaledger.finance.ocds_models import (
    NormalizedAward,
    NormalizedParty,
    NormalizedRelease,
    NormalizedTender,
)
from naijaledger.finance.portal_vocab import normalize_portal_status, portal_status_for_public
from naijaledger.seeds.catalog import SEED_ADDED_BY
from naijaledger.sources.models import SourceCreate
from naijaledger.sources.service import create_source

_FIXTURES = Path(__file__).parent / "fixtures"


def test_parse_naira_and_dates() -> None:
    assert parse_naira_amount("₦947,554.05") == 947554.05
    assert parse_naira_amount("N25,000,000.00") == 25_000_000.0
    assert parse_naira_amount("149,751,772") == 149_751_772.0
    # Founder #261 sample (ONALAR / Ekiti BPP).
    assert parse_naira_amount("₦375,000,000.00") == 375_000_000.0
    assert parse_naira_amount("375,000,000") == 375_000_000.0
    assert parse_naira_amount("not-a-price") is None
    assert parse_naira_amount("not-a-number") is None
    assert parse_portal_date("Monday, July 6, 2026") == "2026-07-06"
    assert parse_portal_date("Jul 14, 2020") == "2020-07-14"  # Adamawa list cards
    assert parse_portal_date("2026-08-03 13:28:05") == "2026-08-03"
    assert parse_portal_date("2026-07-13T15:27:58") == "2026-07-13"
    assert parse_portal_date("29-06-2026") == "2026-06-29"
    assert parse_portal_date("29-06-2026 13:29:29") == "2026-06-29"
    assert parse_portal_date("") is None


def test_normalize_portal_status() -> None:
    assert normalize_portal_status("Valid") == "Valid"
    assert normalize_portal_status("valid") == "Valid"
    assert normalize_portal_status("VALID") == "Valid"
    assert normalize_portal_status("completed") == "Completed"
    assert normalize_portal_status("COMPLETED") == "Completed"
    assert normalize_portal_status("Ongoing") == "Ongoing"
    assert normalize_portal_status("Active") is None  # unknown → keep raw only
    assert normalize_portal_status("") is None
    assert normalize_portal_status(None) is None
    assert portal_status_for_public("Valid", "VALID") == "Valid"
    assert portal_status_for_public(None, "Active") == "Active"
    assert portal_status_for_public(None, "  ") is None


def test_ekiti_html_to_ocds_package_fixture() -> None:
    html = (_FIXTURES / "ekiti_procurements.html").read_bytes()
    package = ekiti_html_to_ocds_package(html, max_rows=10)
    assert package["meta"]["release_count"] == 2
    ocids = {release["ocid"] for release in package["releases"]}
    assert "ocds-6olpk7-BSP/BPP/CONO/72026/77421663" in ocids
    raw_first = next(r for r in package["releases"] if "BSP" in r["ocid"])
    assert raw_first["tender"]["nlStatusRaw"] == "Valid"
    assert raw_first["tender"]["nlStatusDisplay"] == "Valid"
    assert raw_first["tender"]["nlPublicationDate"] == "2026-07-06"
    assert raw_first["tender"]["nlPortalClass"] == "GOVERNMENT ORGANISATION (GO)"
    releases = normalize_ocds_document(package)
    assert len(releases) == 2
    assert all(release.tender is not None for release in releases)
    assert all(release.tender is not None and release.tender.method is None for release in releases)
    assert all(release.awards for release in releases)
    first = next(r for r in releases if "BSP" in r.ocid)
    assert first.tender is not None
    assert first.tender.state_code == "EK"
    assert first.tender.lga == "ADO-EKITI"
    assert first.tender.fiscal_year == 2026
    assert first.tender.meta is not None
    assert first.tender.meta["status_raw"] == "Valid"
    assert first.tender.meta["status_display"] == "Valid"
    assert first.tender.meta["publication_date"] == "2026-07-06"
    assert first.tender.meta["portal_class"] == "GOVERNMENT ORGANISATION (GO)"
    supplier = next(p for p in first.parties.values() if p.party_type == "company")
    assert supplier.meta is not None
    assert supplier.meta["portal_class"] == "GOVERNMENT ORGANISATION (GO)"
    assert supplier.meta["portal_asset_range"] == "₦250,000,001 and above"
    assert supplier.meta["portal_employee_count"] == "66"
    second = next(r for r in releases if "MIPU" in r.ocid)
    assert second.tender is not None
    assert second.tender.state_code == "EK"
    assert second.tender.lga is None  # "EKITI- STATE" is not an LGA
    assert second.tender.fiscal_year == 2026
    assert second.tender.meta is not None
    assert second.tender.meta["portal_class"] == "LIMITED LIABILITY COMPANY (LIMITED BY SHARES)"
    company = next(p for p in second.parties.values() if p.party_type == "company")
    assert company.meta is not None
    assert company.meta["portal_class"] == "LIMITED LIABILITY COMPANY (LIMITED BY SHARES)"
    assert company.meta["portal_asset_range"] == "₦5,000,001 to ₦10,000,000"
    assert company.meta["portal_employee_count"] == "0"


def test_osun_html_to_ocds_package_fixture() -> None:
    html = (_FIXTURES / "osun_awarded_contracts.html").read_bytes()
    package = osun_html_to_ocds_package(html, max_rows=10)
    assert package["meta"]["release_count"] == 2
    assert package["meta"]["method_version"] == "osun-html-awarded-contracts-3"
    ocids = {release["ocid"] for release in package["releases"]}
    assert "ocds-xwwr9a-051595-OS/WT/01-NG" in ocids
    assert "ocds-xwwr9a-051598-OS/WT/01-NG" in ocids
    releases = normalize_ocds_document(package)
    assert len(releases) == 2
    assert all(release.tender is not None for release in releases)
    assert all(release.awards for release in releases)
    for release in releases:
        assert release.tender is not None
        assert release.tender.state_code == "OS"
        assert release.tender.fiscal_year == 2026
        assert release.awards[0].ocds_award_id == f"{release.ocid}:award:0"
        assert release.tender.meta is not None
        # Osun "Active" is unknown to the Ekiti fold — raw kept, no invented display.
        assert release.tender.meta["status_raw"] == "Active"
        assert "status_display" not in release.tender.meta
        assert release.tender.meta["publication_date"] == "2026-07-13"
    lot1 = next(r for r in releases if "051595" in r.ocid)
    assert lot1.tender is not None
    assert lot1.tender.value_amount == 1_025_327_837_038  # naira → kobo
    assert lot1.awards[0].value_amount == 1_025_327_837_038
    # Osun fixture has no Class/Asset/Employee columns — supplier omits those keys.
    for release in releases:
        supplier = next(p for p in release.parties.values() if p.party_type == "company")
        assert supplier.meta is not None
        assert "portal_class" not in supplier.meta
        assert "portal_asset_range" not in supplier.meta
        assert "portal_employee_count" not in supplier.meta


def test_party_portal_meta_survives_roles_only_reload(db_connection) -> None:
    """Shallow-merge keeps Class/Asset/Employee when a later load only carries roles."""
    seeded = _upsert_party(
        db_connection,
        NormalizedParty(
            party_type="company",
            canonical_name="Merge Probe Contractor",
            meta={
                "roles": ["supplier"],
                "portal_class": "LIMITED LIABILITY COMPANY (LIMITED BY SHARES)",
                "portal_asset_range": "₦1 to ₦5,000,000",
                "portal_employee_count": "3",
            },
        ),
    )
    _upsert_party(
        db_connection,
        NormalizedParty(
            party_type="company",
            canonical_name="Merge Probe Contractor",
            meta={"roles": ["supplier"]},
        ),
    )
    kept = db_connection.execute(
        text("SELECT meta FROM parties WHERE id = :id"),
        {"id": seeded},
    ).one()
    assert kept.meta["roles"] == ["supplier"]
    assert kept.meta["portal_class"] == "LIMITED LIABILITY COMPANY (LIMITED BY SHARES)"
    assert kept.meta["portal_asset_range"] == "₦1 to ₦5,000,000"
    assert kept.meta["portal_employee_count"] == "3"

    _upsert_party(
        db_connection,
        NormalizedParty(
            party_type="company",
            canonical_name="Merge Probe Contractor",
            meta={
                "roles": ["supplier"],
                "portal_class": "GOVERNMENT ORGANISATION (GO)",
            },
        ),
    )
    overwritten = db_connection.execute(
        text("SELECT meta FROM parties WHERE id = :id"),
        {"id": seeded},
    ).one()
    assert overwritten.meta["portal_class"] == "GOVERNMENT ORGANISATION (GO)"
    assert overwritten.meta["portal_asset_range"] == "₦1 to ₦5,000,000"
    assert overwritten.meta["portal_employee_count"] == "3"


def test_osun_unparseable_amount_stays_null() -> None:
    html = (_FIXTURES / "osun_awarded_contracts.html").read_text(encoding="utf-8")
    # Fixture stores naira as &#x20a6; (HTML entity); mutate the digit string only.
    mutated = html.replace("10,253,278,370.38", "not-a-price", 1)
    package = osun_html_to_ocds_package(mutated.encode("utf-8"), max_rows=10)
    lot1 = next(r for r in package["releases"] if "051595" in r["ocid"])
    assert "value" not in lot1["tender"]
    assert "value" not in lot1["awards"][0]
    releases = normalize_ocds_document(package)
    normalized = next(r for r in releases if "051595" in r.ocid)
    assert normalized.tender is not None
    assert normalized.tender.value_amount is None
    assert normalized.awards[0].value_amount is None


def test_adapter_for_ekiti_html() -> None:
    adapter = adapter_for_source(source_url=EKITI_URL, document_format="html")
    assert adapter is not None
    assert adapter.adapter_id == "ekiti-html-table"
    assert adapter.method_version == "ekiti-html-table-4"
    assert adapter.identity == "legacy"
    assert adapter_for_source(source_url="https://example.com/x", document_format="html") is None


def test_adapter_for_osun_html() -> None:
    adapter = adapter_for_source(source_url=OSUN_URL, document_format="html")
    assert adapter is not None
    assert adapter.adapter_id == "osun-html-awarded-contracts"
    assert adapter.method_version == "osun-html-awarded-contracts-3"
    assert adapter.identity == "ocp"


def test_load_ekiti_html_persists_parties_and_tenders(db_connection) -> None:
    source = create_source(
        db_connection,
        SourceCreate(
            name="Ekiti fixture source",
            jurisdiction="state",
            region="Ekiti",
            category="procurement",
            url=EKITI_URL,
            fetch_method="scrapling",
            format="html",
            added_by=SEED_ADDED_BY,
        ),
    )
    fetch_id = db_connection.execute(
        text(
            """
            INSERT INTO fetch_records (
                source_id, url, requested_at, status_code, ok, sha256, archive_key
            ) VALUES (
                :source_id, :url, now(), 200, true, 'ekiti-html-hash', 'sha256/ekiti-html-hash'
            )
            RETURNING id
            """
        ),
        {"source_id": source.id, "url": source.url},
    ).scalar_one()
    document_id = db_connection.execute(
        text(
            """
            INSERT INTO documents (
                source_id, first_fetch_id, sha256, format, archive_key, title
            ) VALUES (
                :source_id, :fetch_id, 'ekiti-html-hash', 'html',
                'sha256/ekiti-html-hash', 'Ekiti fixture'
            )
            RETURNING id
            """
        ),
        {"source_id": source.id, "fetch_id": fetch_id},
    ).scalar_one()

    html = (_FIXTURES / "ekiti_procurements.html").read_bytes()
    summary = run_normalize_load_for_document(
        db_connection,
        document_id,
        minio_client=object(),  # unused when data_override set
        bucket="unused",
        max_rows=10,
        data_override=html,
    )
    assert summary["skipped"] is False
    assert summary["release_count"] == 2
    assert summary["tenders_upserted"] == 2
    assert summary["parties_upserted"] >= 2

    tender_count = db_connection.execute(text("SELECT count(*) FROM tenders")).scalar_one()
    party_count = db_connection.execute(text("SELECT count(*) FROM parties")).scalar_one()
    assert tender_count >= 2
    assert party_count >= 2

    geo = db_connection.execute(
        text(
            """
            SELECT state_code, lga, fiscal_year, meta FROM tenders
            WHERE ocid LIKE '%BSP%'
            """
        )
    ).one()
    assert geo.state_code == "EK"
    assert geo.lga == "ADO-EKITI"
    assert geo.fiscal_year == 2026
    assert geo.meta["status_raw"] == "Valid"
    assert geo.meta["status_display"] == "Valid"
    assert geo.meta["publication_date"] == "2026-07-06"
    assert geo.meta["portal_class"] == "GOVERNMENT ORGANISATION (GO)"

    company = db_connection.execute(
        text(
            """
            SELECT meta FROM parties
            WHERE party_type = 'company'
              AND canonical_name = 'THE EXECUTIVE SECRETARY'
            """
        )
    ).one()
    assert company.meta["portal_class"] == "GOVERNMENT ORGANISATION (GO)"
    assert company.meta["portal_asset_range"] == "₦250,000,001 and above"
    assert company.meta["portal_employee_count"] == "66"

    second = run_normalize_load_for_document(
        db_connection,
        document_id,
        minio_client=object(),
        bucket="unused",
        max_rows=10,
        data_override=html,
    )
    assert second["release_count"] == 2
    assert db_connection.execute(text("SELECT count(*) FROM tenders")).scalar_one() == tender_count


def test_load_osun_html_ocp_identity_idempotent(db_connection) -> None:
    source = create_source(
        db_connection,
        SourceCreate(
            name="Osun fixture source",
            jurisdiction="state",
            region="Osun",
            category="procurement",
            url=OSUN_URL,
            fetch_method="scrapling",
            format="html",
            added_by=SEED_ADDED_BY,
        ),
    )
    fetch_id = db_connection.execute(
        text(
            """
            INSERT INTO fetch_records (
                source_id, url, requested_at, status_code, ok, sha256, archive_key
            ) VALUES (
                :source_id, :url, now(), 200, true, 'osun-html-hash', 'sha256/osun-html-hash'
            )
            RETURNING id
            """
        ),
        {"source_id": source.id, "url": source.url},
    ).scalar_one()
    document_id = db_connection.execute(
        text(
            """
            INSERT INTO documents (
                source_id, first_fetch_id, sha256, format, archive_key, title
            ) VALUES (
                :source_id, :fetch_id, 'osun-html-hash', 'html',
                'sha256/osun-html-hash', 'Osun fixture'
            )
            RETURNING id
            """
        ),
        {"source_id": source.id, "fetch_id": fetch_id},
    ).scalar_one()

    html = (_FIXTURES / "osun_awarded_contracts.html").read_bytes()
    summary = run_normalize_load_for_document(
        db_connection,
        document_id,
        minio_client=object(),
        bucket="unused",
        max_rows=10,
        data_override=html,
    )
    assert summary["skipped"] is False
    assert summary["release_count"] == 2
    assert summary["tenders_upserted"] == 2
    assert summary["awards_upserted"] == 2

    tender_count = db_connection.execute(text("SELECT count(*) FROM tenders")).scalar_one()
    award_count = db_connection.execute(text("SELECT count(*) FROM awards")).scalar_one()
    assert tender_count == 2
    assert award_count == 2

    geo = db_connection.execute(
        text(
            """
            SELECT state_code, fiscal_year, meta->>'source_kind' AS source_kind
            FROM tenders
            WHERE ocid = 'ocds-xwwr9a-051595-OS/WT/01-NG'
            """
        )
    ).one()
    assert geo.state_code == "OS"
    assert geo.fiscal_year == 2026
    assert geo.source_kind == "live_portal"

    award_meta = db_connection.execute(
        text(
            """
            SELECT meta->>'ocds_award_id' AS ocds_award_id, meta->>'source_kind' AS source_kind
            FROM awards
            WHERE meta->>'ocds_award_id' = 'ocds-xwwr9a-051595-OS/WT/01-NG:award:0'
            """
        )
    ).one()
    assert award_meta.ocds_award_id == "ocds-xwwr9a-051595-OS/WT/01-NG:award:0"
    assert award_meta.source_kind == "live_portal"

    second = run_normalize_load_for_document(
        db_connection,
        document_id,
        minio_client=object(),
        bucket="unused",
        max_rows=10,
        data_override=html,
    )
    assert second["release_count"] == 2
    assert db_connection.execute(text("SELECT count(*) FROM tenders")).scalar_one() == tender_count
    assert db_connection.execute(text("SELECT count(*) FROM awards")).scalar_one() == award_count


def test_osun_ocp_identity_supplier_drift_does_not_double_count(db_connection) -> None:
    """Award lookup under identity=ocp is (tender, ocds_award_id) — not supplier."""
    ocid = "ocds-xwwr9a-051595-OS/WT/01-NG"
    award_id = f"{ocid}:award:0"
    first = NormalizedRelease(
        ocid=ocid,
        parties={
            "agency": NormalizedParty(party_type="agency", canonical_name="MINISTRY OF WORKS"),
            "supplier-a": NormalizedParty(
                party_type="company", canonical_name="GREAT ENYORK TECHNOLOGY LIMITED"
            ),
        },
        tender=NormalizedTender(
            ocid=ocid,
            agency_ref="agency",
            title="LOT 1",
            method=None,
            value_amount=100,
            currency="NGN",
            state_code="OS",
            meta={"source_kind": "live_portal"},
        ),
        awards=[
            NormalizedAward(
                ocds_award_id=award_id,
                supplier_ref="supplier-a",
                value_amount=100,
                currency="NGN",
                meta={"source_kind": "live_portal"},
            )
        ],
    )
    load_normalized_release(db_connection, first, identity="ocp")
    drifted = NormalizedRelease(
        ocid=ocid,
        parties={
            "agency": NormalizedParty(party_type="agency", canonical_name="MINISTRY OF WORKS"),
            "supplier-b": NormalizedParty(
                party_type="company",
                canonical_name="GREAT ENYORK TECHNOLOGY LTD",  # slight string drift
            ),
        },
        tender=NormalizedTender(
            ocid=ocid,
            agency_ref="agency",
            title="LOT 1",
            method=None,
            value_amount=100,
            currency="NGN",
            state_code="OS",
            meta={"source_kind": "live_portal"},
        ),
        awards=[
            NormalizedAward(
                ocds_award_id=award_id,
                supplier_ref="supplier-b",
                value_amount=100,
                currency="NGN",
                meta={"source_kind": "live_portal"},
            )
        ],
    )
    load_normalized_release(db_connection, drifted, identity="ocp")
    assert db_connection.execute(text("SELECT count(*) FROM tenders")).scalar_one() == 1
    assert (
        db_connection.execute(
            text(
                """
                SELECT count(*) FROM awards
                WHERE meta->>'ocds_award_id' = :award_id
                """
            ),
            {"award_id": award_id},
        ).scalar_one()
        == 1
    )


def test_anambra_html_to_ocds_package_fixture() -> None:
    html = (_FIXTURES / "anambra_awarded_contracts.html").read_bytes()
    package = anambra_html_to_ocds_package(html, max_rows=10)
    # 3 distinct OCIDs (duplicate row skipped); unparseable amount still yields a release.
    assert package["meta"]["release_count"] == 3
    ocids = {release["ocid"] for release in package["releases"]}
    assert "ocds-j74acu-109857-AN/MOL/05-NG" in ocids
    assert "ocds-j74acu-108889-AN/WRK/01-NG" in ocids
    assert "ocds-j74acu-109158-AN/HLT/02-NG" in ocids

    lands = next(r for r in package["releases"] if "MOL" in r["ocid"])
    assert lands["tender"]["value"]["amount"] == 149_751_772.0
    assert lands["tender"]["nlStateCode"] == "AN"
    assert lands["awards"][0]["date"] == "2026-06-29T00:00:00Z"
    assert lands["awards"][0]["id"] == "ocds-j74acu-109857-AN/MOL/05-NG-award"

    health = next(r for r in package["releases"] if "HLT" in r["ocid"])
    assert "value" not in health["tender"]
    assert "value" not in health["awards"][0]

    releases = normalize_ocds_document(package)
    assert len(releases) == 3
    assert all(release.tender is not None for release in releases)
    assert all(release.awards for release in releases)
    first = next(r for r in releases if "MOL" in r.ocid)
    assert first.tender is not None
    assert first.tender.state_code == "AN"
    assert first.tender.fiscal_year == 2026


def test_adapter_for_anambra_html() -> None:
    adapter = adapter_for_source(source_url=ANAMBRA_URL, document_format="html")
    assert adapter is not None
    assert adapter.adapter_id == "anambra-html-table"
    assert adapter.method_version == "anambra-html-table-2"
    assert adapter.identity == "ocp"


def test_load_anambra_html_persists_idempotent_with_provenance(db_connection) -> None:
    source = create_source(
        db_connection,
        SourceCreate(
            name="Anambra fixture source",
            jurisdiction="state",
            region="Anambra",
            category="procurement",
            url=ANAMBRA_URL,
            fetch_method="scrapling",
            format="html",
            added_by=SEED_ADDED_BY,
        ),
    )
    fetch_id = db_connection.execute(
        text(
            """
            INSERT INTO fetch_records (
                source_id, url, requested_at, status_code, ok, sha256, archive_key
            ) VALUES (
                :source_id, :url, now(), 200, true, 'anambra-html-hash', 'sha256/anambra-html-hash'
            )
            RETURNING id
            """
        ),
        {"source_id": source.id, "url": source.url},
    ).scalar_one()
    document_id = db_connection.execute(
        text(
            """
            INSERT INTO documents (
                source_id, first_fetch_id, sha256, format, archive_key, title
            ) VALUES (
                :source_id, :fetch_id, 'anambra-html-hash', 'html',
                'sha256/anambra-html-hash', 'Anambra fixture'
            )
            RETURNING id
            """
        ),
        {"source_id": source.id, "fetch_id": fetch_id},
    ).scalar_one()

    html = (_FIXTURES / "anambra_awarded_contracts.html").read_bytes()
    summary = run_normalize_load_for_document(
        db_connection,
        document_id,
        minio_client=object(),
        bucket="unused",
        max_rows=10,
        data_override=html,
    )
    assert summary["skipped"] is False
    assert summary["release_count"] == 3
    assert summary["tenders_upserted"] == 3
    assert summary["parties_upserted"] >= 2
    assert summary["awards_upserted"] >= 2

    tender_count = db_connection.execute(text("SELECT count(*) FROM tenders")).scalar_one()
    assert tender_count == 3

    geo = db_connection.execute(
        text(
            """
            SELECT state_code, fiscal_year, meta->>'source_kind' AS source_kind,
                   value_amount
            FROM tenders
            WHERE ocid LIKE '%MOL%'
            """
        )
    ).one()
    assert geo.state_code == "AN"
    assert geo.fiscal_year == 2026
    assert geo.source_kind == "live_portal"
    live_amount = geo.value_amount
    assert live_amount is not None and live_amount > 0
    live_ocid = db_connection.execute(
        text("SELECT ocid FROM tenders WHERE ocid LIKE '%MOL%'")
    ).scalar_one()

    health_value = db_connection.execute(
        text(
            """
            SELECT a.value_amount
            FROM awards a
            JOIN tenders t ON t.id = a.tender_id
            WHERE t.ocid LIKE '%HLT%'
            """
        )
    ).scalar_one()
    assert health_value is None

    edge_count = db_connection.execute(
        text(
            """
            SELECT count(*) FROM provenance_edges
            WHERE document_id = :document_id
              AND subject_type IN ('tender', 'award', 'party')
            """
        ),
        {"document_id": document_id},
    ).scalar_one()
    assert edge_count >= 3

    second = run_normalize_load_for_document(
        db_connection,
        document_id,
        minio_client=object(),
        bucket="unused",
        max_rows=10,
        data_override=html,
    )
    assert second["release_count"] == 3
    assert db_connection.execute(text("SELECT count(*) FROM tenders")).scalar_one() == tender_count

    # Publication 127 archive must not replace a non-null live Anambra amount.
    archive = NormalizedRelease(
        ocid=live_ocid,
        parties={
            "a": NormalizedParty(party_type="agency", canonical_name="Archive overwrite agency"),
        },
        tender=NormalizedTender(
            ocid=live_ocid,
            agency_ref="a",
            title="Archive should not win",
            method="direct",
            value_amount=1,
            currency="NGN",
            state_code="AN",
            meta={"source_kind": "ocp_registry", "ocp_publication_id": "127"},
        ),
        awards=[],
        contracts=[],
    )
    load_normalized_release(db_connection, archive, identity="ocp")
    protected = db_connection.execute(
        text(
            """
            SELECT title, value_amount, meta->>'source_kind' AS source_kind
            FROM tenders WHERE ocid = :ocid
            """
        ),
        {"ocid": live_ocid},
    ).one()
    assert protected.value_amount == live_amount
    assert protected.source_kind == "live_portal"
    assert protected.title != "Archive should not win"


def test_parse_sokoto_award_date() -> None:
    assert parse_portal_date("11 Dec 2024") == "2024-12-11"
    assert parse_portal_date("05 Nov 2025") == "2025-11-05"


def test_kogi_html_to_ocds_package_fixture() -> None:
    html = (_FIXTURES / "kogi_award_contract.html").read_bytes()
    package = kogi_html_to_ocds_package(html, max_rows=10)
    # Two 9-cell rows + one 10-cell Status row + one null-amount row.
    assert package["meta"]["release_count"] == 4
    assert package["meta"]["method_version"] == "kogi-html-awarded-contracts-2"
    ocids = {release["ocid"] for release in package["releases"]}
    assert "ocds-2xftg1-085340-KGS/MHUD/003-NG" in ocids
    assert "ocds-2xftg1-085350-KGS/MHUD/010-NG" in ocids
    assert "ocds-2xftg1-fixture-null-amount-NG" in ocids

    hostel = next(r for r in package["releases"] if "085340" in r["ocid"])
    assert hostel["tender"]["value"]["amount"] == 1_479_320_889.0
    assert hostel["tender"]["nlStateCode"] == "KO"
    assert hostel["awards"][0]["suppliers"][0]["name"] == "QIBLAH GLOBAL OPTIONS LTD"
    assert "nlStatusRaw" not in hostel["tender"]  # Status cell absent — not invented
    assert hostel["meta"]["status_column_absent"] is True

    with_status = next(r for r in package["releases"] if "085350" in r["ocid"])
    assert with_status["awards"][0]["suppliers"][0]["name"] == "DELTA ROCK BUILDERS LTD"
    assert with_status["tender"]["nlStatusRaw"] == "Active"
    assert with_status["tender"]["nlFiscalYear"] == 2026
    assert with_status["awards"][0]["date"] == "2026-09-02T00:00:00Z"
    assert with_status["meta"]["status_column_absent"] is False

    null_amt = next(r for r in package["releases"] if "null-amount" in r["ocid"])
    assert "value" not in null_amt["tender"]
    assert "value" not in null_amt["awards"][0]

    releases = normalize_ocds_document(package)
    assert len(releases) == 4
    first = next(r for r in releases if "085340" in r.ocid)
    assert first.tender is not None
    assert first.tender.state_code == "KO"


def test_adapter_for_kogi_html() -> None:
    adapter = adapter_for_source(source_url=KOGI_URL, document_format="html")
    assert adapter is not None
    assert adapter.adapter_id == "kogi-html-awarded-contracts"
    assert adapter.method_version == "kogi-html-awarded-contracts-2"
    assert adapter.identity == "legacy"


def test_load_kogi_html_idempotent(db_connection) -> None:
    source = create_source(
        db_connection,
        SourceCreate(
            name="Kogi fixture source",
            jurisdiction="state",
            region="Kogi",
            category="procurement",
            url=KOGI_URL,
            fetch_method="scrapling",
            format="html",
            added_by=SEED_ADDED_BY,
        ),
    )
    fetch_id = db_connection.execute(
        text(
            """
            INSERT INTO fetch_records (
                source_id, url, requested_at, status_code, ok, sha256, archive_key
            ) VALUES (
                :source_id, :url, now(), 200, true, 'kogi-html-hash', 'sha256/kogi-html-hash'
            )
            RETURNING id
            """
        ),
        {"source_id": source.id, "url": source.url},
    ).scalar_one()
    document_id = db_connection.execute(
        text(
            """
            INSERT INTO documents (
                source_id, first_fetch_id, sha256, format, archive_key, title
            ) VALUES (
                :source_id, :fetch_id, 'kogi-html-hash', 'html',
                'sha256/kogi-html-hash', 'Kogi fixture'
            )
            RETURNING id
            """
        ),
        {"source_id": source.id, "fetch_id": fetch_id},
    ).scalar_one()
    html = (_FIXTURES / "kogi_award_contract.html").read_bytes()
    first = run_normalize_load_for_document(
        db_connection,
        document_id,
        minio_client=object(),
        bucket="unused",
        max_rows=10,
        data_override=html,
    )
    assert first["release_count"] == 4
    tender_count = db_connection.execute(text("SELECT count(*) FROM tenders")).scalar_one()
    assert tender_count == 4
    second = run_normalize_load_for_document(
        db_connection,
        document_id,
        minio_client=object(),
        bucket="unused",
        max_rows=10,
        data_override=html,
    )
    assert second["release_count"] == 4
    assert db_connection.execute(text("SELECT count(*) FROM tenders")).scalar_one() == tender_count


def test_sokoto_html_to_ocds_package_fixture() -> None:
    html = (_FIXTURES / "sokoto_award_publications.html").read_bytes()
    package = sokoto_html_to_ocds_package(html, max_rows=10)
    # Notice table contributes zero; only the two award rows.
    assert package["meta"]["release_count"] == 2
    assert package["meta"]["coverage"] == "homepage-award-table-only"
    again = sokoto_html_to_ocds_package(html, max_rows=10)
    assert {r["ocid"] for r in package["releases"]} == {r["ocid"] for r in again["releases"]}
    for release in package["releases"]:
        assert release["ocid"].startswith("ocds-nl-so-")
        assert release["meta"]["ocid_synthetic"] is True
        assert release["tender"]["nlStateCode"] == "SO"
    solar = next(r for r in package["releases"] if "SOLAR" in r["tender"]["title"])
    assert solar["tender"]["value"]["amount"] == 2_445_694_875.0
    assert solar["awards"][0]["date"] == "2024-12-11T00:00:00Z"
    assert "ABLEFIELD" in solar["awards"][0]["suppliers"][0]["name"]
    assert "contract_duration" not in solar["meta"]  # dash duration dropped
    orchard = next(r for r in package["releases"] if "ORCHARD" in r["tender"]["title"])
    assert orchard["meta"]["contract_duration"] == "6 Months"

    releases = normalize_ocds_document(package)
    assert len(releases) == 2
    assert all(r.tender is not None and r.tender.state_code == "SO" for r in releases)
    orchard_n = next(r for r in releases if r.ocid == orchard["ocid"])
    assert orchard_n.tender is not None
    assert orchard_n.tender.meta is not None
    assert orchard_n.tender.meta["ocid_synthetic"] is True
    assert orchard_n.tender.meta["coverage"] == "homepage-award-table-only"
    assert orchard_n.tender.meta["contract_duration"] == "6 Months"


def test_adapter_for_sokoto_html() -> None:
    adapter = adapter_for_source(source_url=SOKOTO_URL, document_format="html")
    assert adapter is not None
    assert adapter.adapter_id == "sokoto-html-award-publications"
    assert adapter.identity == "legacy"


def test_load_sokoto_html_idempotent(db_connection) -> None:
    source = create_source(
        db_connection,
        SourceCreate(
            name="Sokoto fixture source",
            jurisdiction="state",
            region="Sokoto",
            category="procurement",
            url=SOKOTO_URL,
            fetch_method="scrapling",
            format="html",
            added_by=SEED_ADDED_BY,
        ),
    )
    fetch_id = db_connection.execute(
        text(
            """
            INSERT INTO fetch_records (
                source_id, url, requested_at, status_code, ok, sha256, archive_key
            ) VALUES (
                :source_id, :url, now(), 200, true, 'sokoto-html-hash', 'sha256/sokoto-html-hash'
            )
            RETURNING id
            """
        ),
        {"source_id": source.id, "url": source.url},
    ).scalar_one()
    document_id = db_connection.execute(
        text(
            """
            INSERT INTO documents (
                source_id, first_fetch_id, sha256, format, archive_key, title
            ) VALUES (
                :source_id, :fetch_id, 'sokoto-html-hash', 'html',
                'sha256/sokoto-html-hash', 'Sokoto fixture'
            )
            RETURNING id
            """
        ),
        {"source_id": source.id, "fetch_id": fetch_id},
    ).scalar_one()
    html = (_FIXTURES / "sokoto_award_publications.html").read_bytes()
    first = run_normalize_load_for_document(
        db_connection,
        document_id,
        minio_client=object(),
        bucket="unused",
        max_rows=10,
        data_override=html,
    )
    assert first["release_count"] == 2
    tender_count = db_connection.execute(text("SELECT count(*) FROM tenders")).scalar_one()
    assert tender_count == 2
    meta_row = db_connection.execute(
        text(
            """
            SELECT meta->>'ocid_synthetic' AS ocid_synthetic,
                   meta->>'coverage' AS coverage,
                   meta->>'contract_duration' AS contract_duration
            FROM tenders
            WHERE meta->>'contract_duration' = '6 Months'
            """
        )
    ).one()
    assert meta_row.ocid_synthetic == "true"
    assert meta_row.coverage == "homepage-award-table-only"
    assert meta_row.contract_duration == "6 Months"
    second = run_normalize_load_for_document(
        db_connection,
        document_id,
        minio_client=object(),
        bucket="unused",
        max_rows=10,
        data_override=html,
    )
    assert second["release_count"] == 2
    assert db_connection.execute(text("SELECT count(*) FROM tenders")).scalar_one() == tender_count


def test_benue_html_to_ocds_package_fixture() -> None:
    html = (_FIXTURES / "benue_all_awards.html").read_bytes()
    package = benue_html_to_ocds_package(html, max_rows=10)
    assert package["meta"]["release_count"] == 4
    assert package["meta"]["method_version"] == "benue-data-page-awards-1"
    ocids = {r["ocid"] for r in package["releases"]}
    assert "ocds-nl-be-6313" in ocids
    assert "ocds-nl-be-999001" in ocids
    assert "ocds-nl-be-6295" in ocids

    transformers = next(r for r in package["releases"] if r["ocid"] == "ocds-nl-be-6313")
    assert transformers["tender"]["value"]["amount"] == 1_196_898_671.97
    assert transformers["tender"]["nlStateCode"] == "BE"
    assert transformers["tender"]["nlFiscalYear"] == 2026
    assert "JATIMA" in transformers["awards"][0]["suppliers"][0]["name"]
    assert transformers["meta"]["award_status"] == "Awarded"
    assert transformers["meta"]["project_status"] == "Ongoing"

    null_amt = next(r for r in package["releases"] if r["ocid"] == "ocds-nl-be-999001")
    assert "value" not in null_amt["tender"]
    assert "value" not in null_amt["awards"][0]

    no_ministry = next(r for r in package["releases"] if r["ocid"] == "ocds-nl-be-6295")
    assert no_ministry["tender"]["value"]["amount"] == 85_060_410.5
    assert no_ministry["tender"]["procuringEntity"]["name"] == "Unknown agency"

    releases = normalize_ocds_document(package)
    assert len(releases) == 4
    first = next(r for r in releases if r.ocid == "ocds-nl-be-6313")
    assert first.tender is not None
    assert first.tender.state_code == "BE"
    assert first.tender.meta is not None
    assert first.tender.meta["publisher_award_id"] == 6313
    assert first.tender.meta["ocid_synthetic"] is True
    assert first.tender.meta["award_status"] == "Awarded"
    assert first.tender.meta["project_status"] == "Ongoing"
    missing = next(r for r in releases if r.ocid == "ocds-nl-be-6295")
    assert missing.tender is not None
    assert missing.tender.agency_ref is not None


def test_adapter_for_benue_html() -> None:
    adapter = adapter_for_source(source_url=BENUE_URL, document_format="html")
    assert adapter is not None
    assert adapter.adapter_id == "benue-data-page-awards"
    assert adapter.identity == "legacy"


def test_load_benue_html_idempotent(db_connection) -> None:
    source = create_source(
        db_connection,
        SourceCreate(
            name="Benue fixture source",
            jurisdiction="state",
            region="Benue",
            category="procurement",
            url=BENUE_URL,
            fetch_method="scrapling",
            format="html",
            added_by=SEED_ADDED_BY,
        ),
    )
    fetch_id = db_connection.execute(
        text(
            """
            INSERT INTO fetch_records (
                source_id, url, requested_at, status_code, ok, sha256, archive_key
            ) VALUES (
                :source_id, :url, now(), 200, true, 'benue-html-hash', 'sha256/benue-html-hash'
            )
            RETURNING id
            """
        ),
        {"source_id": source.id, "url": source.url},
    ).scalar_one()
    document_id = db_connection.execute(
        text(
            """
            INSERT INTO documents (
                source_id, first_fetch_id, sha256, format, archive_key, title
            ) VALUES (
                :source_id, :fetch_id, 'benue-html-hash', 'html',
                'sha256/benue-html-hash', 'Benue fixture'
            )
            RETURNING id
            """
        ),
        {"source_id": source.id, "fetch_id": fetch_id},
    ).scalar_one()
    html = (_FIXTURES / "benue_all_awards.html").read_bytes()
    first = run_normalize_load_for_document(
        db_connection,
        document_id,
        minio_client=object(),
        bucket="unused",
        max_rows=10,
        data_override=html,
    )
    assert first["release_count"] == 4
    tender_count = db_connection.execute(text("SELECT count(*) FROM tenders")).scalar_one()
    assert tender_count == 4
    second = run_normalize_load_for_document(
        db_connection,
        document_id,
        minio_client=object(),
        bucket="unused",
        max_rows=10,
        data_override=html,
    )
    assert second["release_count"] == 4
    assert db_connection.execute(text("SELECT count(*) FROM tenders")).scalar_one() == tender_count


def test_adamawa_html_to_ocds_package_fixture() -> None:
    html = (_FIXTURES / "adamawa_projects.html").read_bytes()
    package = adamawa_html_to_ocds_package(html, max_rows=10)
    assert package["meta"]["release_count"] == 2
    assert package["meta"]["method_version"] == "adamawa-html-projects-1"
    by_ocid = {r["ocid"]: r for r in package["releases"]}
    assert by_ocid["ocds-adamawa-2025-001"]["tender"]["value"]["amount"] == 0.0
    assert by_ocid["ocds-adamawa-2025-004"]["tender"]["value"]["amount"] == 700_000_000.0
    assert by_ocid["ocds-adamawa-2025-001"]["awards"] == []
    assert by_ocid["ocds-adamawa-2025-001"]["tender"]["nlStateCode"] == "AD"
    assert by_ocid["ocds-adamawa-2025-001"]["tender"]["nlListDate"] == "2020-07-14"
    assert by_ocid["ocds-adamawa-2025-001"]["tender"]["nlFiscalYear"] == 2020
    assert "publication_date" not in by_ocid["ocds-adamawa-2025-001"]["tender"]
    assert "Mubi North" in by_ocid["ocds-adamawa-2025-001"]["buyer"]["name"]

    releases = normalize_ocds_document(package)
    assert len(releases) == 2
    zero = next(r for r in releases if r.ocid.endswith("001"))
    assert zero.tender is not None
    assert zero.tender.state_code == "AD"
    assert zero.tender.value_amount == 0
    assert zero.tender.fiscal_year == 2020
    assert zero.tender.meta is not None
    assert zero.tender.meta["list_date"] == "2020-07-14"
    assert "publication_date" not in zero.tender.meta
    funded = next(r for r in releases if r.ocid.endswith("004"))
    assert funded.tender is not None
    assert funded.tender.fiscal_year == 2020
    assert funded.tender.meta is not None
    assert funded.tender.meta["list_date"] == "2020-07-14"


def test_adapter_for_adamawa_html() -> None:
    adapter = adapter_for_source(source_url=ADAMAWA_URL, document_format="html")
    assert adapter is not None
    assert adapter.adapter_id == "adamawa-html-projects"
    assert adapter.identity == "legacy"


def test_adamawa_pagination_helpers() -> None:
    assert projects_page_url(1).endswith("/projects")
    assert projects_page_url(2).endswith("?page=2")
    html = (_FIXTURES / "adamawa_projects.html").read_text(encoding="utf-8")
    ocids = extract_page_ocids(html)
    assert "ocds-adamawa-2025-001" in ocids
    cards = extract_card_html_chunks(html)
    assert len(cards) >= 2
    combined = build_combined_projects_html(cards)
    assert b"ocds-adamawa-2025-004" in combined


def test_adamawa_fetch_pages_stops_on_repeat_ocids() -> None:
    from naijaledger.finance.adamawa_projects_fetch import fetch_adamawa_projects_pages

    page1 = (_FIXTURES / "adamawa_projects.html").read_text(encoding="utf-8")
    # Second page repeats the same OCIDs → crawl should stop without duplicating.
    page2 = page1

    class _Resp:
        def __init__(self, text: str, status_code: int = 200) -> None:
            self.text = text
            self.status_code = status_code

    class _Client:
        def __init__(self) -> None:
            self.calls = 0

        def get(self, url: str, **_kwargs: object) -> _Resp:
            self.calls += 1
            if "page=2" in url:
                return _Resp(page2)
            return _Resp(page1)

    client = _Client()
    body, meta = fetch_adamawa_projects_pages(client, max_pages=5, page_delay_s=0)  # type: ignore[arg-type]
    assert client.calls == 2
    assert meta["stop_reason"] == "no_new_ocids"
    assert meta["pages_fetched"] == 1
    assert meta["ocid_count"] == 2
    assert body.count(b"ocds-adamawa-2025-001") == 1


def test_load_adamawa_html_idempotent(db_connection) -> None:
    source = create_source(
        db_connection,
        SourceCreate(
            name="Adamawa fixture source",
            jurisdiction="state",
            region="Adamawa",
            category="procurement",
            url=ADAMAWA_URL,
            fetch_method="scrapling",
            format="html",
            added_by=SEED_ADDED_BY,
        ),
    )
    fetch_id = db_connection.execute(
        text(
            """
            INSERT INTO fetch_records (
                source_id, url, requested_at, status_code, ok, sha256, archive_key
            ) VALUES (
                :source_id, :url, now(), 200, true, 'adamawa-html-hash', 'sha256/adamawa-html-hash'
            )
            RETURNING id
            """
        ),
        {"source_id": source.id, "url": source.url},
    ).scalar_one()
    document_id = db_connection.execute(
        text(
            """
            INSERT INTO documents (
                source_id, first_fetch_id, sha256, format, archive_key, title
            ) VALUES (
                :source_id, :fetch_id, 'adamawa-html-hash', 'html',
                'sha256/adamawa-html-hash', 'Adamawa fixture'
            )
            RETURNING id
            """
        ),
        {"source_id": source.id, "fetch_id": fetch_id},
    ).scalar_one()

    html = (_FIXTURES / "adamawa_projects.html").read_bytes()
    summary = run_normalize_load_for_document(
        db_connection,
        document_id,
        minio_client=object(),
        bucket="unused",
        data_override=html,
    )
    assert summary["skipped"] is False
    assert summary["release_count"] == 2
    assert summary["tenders_upserted"] == 2
    assert summary["awards_upserted"] == 0

    zero = db_connection.execute(
        text(
            """
            SELECT value_amount, fiscal_year, meta->>'list_date' AS list_date
            FROM tenders WHERE ocid = 'ocds-adamawa-2025-001'
            """
        )
    ).one()
    assert zero.value_amount == 0
    assert zero.fiscal_year == 2020
    assert zero.list_date == "2020-07-14"

    tender_count = db_connection.execute(text("SELECT count(*) FROM tenders")).scalar_one()
    assert tender_count == 2
    second = run_normalize_load_for_document(
        db_connection,
        document_id,
        minio_client=object(),
        bucket="unused",
        data_override=html,
    )
    assert second["release_count"] == 2
    assert db_connection.execute(text("SELECT count(*) FROM tenders")).scalar_one() == tender_count
