"""SELECT helpers for public read resources (spec 0023)."""

from __future__ import annotations

from datetime import timedelta
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Connection, Row
from sqlalchemy.exc import NoResultFound

from naijaledger.anomaly.models import Flag
from naijaledger.anomaly.service import FlagNotFoundError, get_flag
from naijaledger.api.schemas import (
    PaymentFilterOptions,
    PaymentFilterParty,
    PublicAward,
    PublicBudgetLine,
    PublicBudgetLineProvenance,
    PublicBudgetLineProvenanceEdge,
    PublicContract,
    PublicFlag,
    PublicJourneyAward,
    PublicJourneyDocument,
    PublicJourneyProvenance,
    PublicMapState,
    PublicParty,
    PublicPartySummary,
    PublicPayment,
    PublicProvenanceEdgeStub,
    PublicSource,
    PublicSubjectProvenance,
    PublicTender,
    PublicTenderJourney,
)
from naijaledger.finance.models import Party
from naijaledger.finance.service import get_party
from naijaledger.finance.site_evidence import sightings_public_fields
from naijaledger.sources.models import SourceRecord
from naijaledger.sources.service import get_source
from naijaledger.sources.types import SourceStatus

_PARTY_PUBLIC_COLUMNS = """
    id, party_type, canonical_name, aliases, meta, merged_into_id, created_at, updated_at
"""


def roles_from_party_meta(meta: dict[str, Any] | None) -> list[str]:
    """Public OCDS roles from parties.meta.roles — never invent; empty when missing."""
    if not isinstance(meta, dict):
        return []
    raw = meta.get("roles")
    if not isinstance(raw, list):
        return []
    roles: list[str] = []
    seen: set[str] = set()
    for item in raw:
        if not isinstance(item, str):
            continue
        role = item.strip().lower()
        if not role or role in seen:
            continue
        seen.add(role)
        roles.append(role)
    return roles


def _public_source_url(*, fetch_url: str | None, source_url: str | None) -> str | None:
    """Prefer the concrete fetch URL; fall back to the source catalog URL. Never invent."""
    for candidate in (fetch_url, source_url):
        if not isinstance(candidate, str):
            continue
        trimmed = candidate.strip()
        if trimmed:
            return trimmed
    return None


def _document_title(title: str | None) -> str | None:
    """Keep a real document title when stored; never substitute the source name."""
    if isinstance(title, str) and title.strip():
        return title.strip()
    return None


_TENDER_COLUMNS = """
    id, ocid, agency_id, title, method, value_amount, currency,
    bidding_opens_at, bidding_closes_at, state_code, lga, fiscal_year,
    created_at, updated_at,
    CASE
      WHEN meta->>'source_kind' = 'ocp_registry' THEN meta->>'ocp_retrieved_on'
      ELSE NULL
    END AS ocp_retrieved_on,
    COALESCE(meta->>'status_display', meta->>'status_raw') AS portal_status,
    meta->>'publication_date' AS publication_date,
    meta->>'portal_class' AS portal_class
"""

_AWARD_COLUMNS = """
    a.id, a.tender_id, a.supplier_id, a.value_amount, a.currency, a.awarded_at,
    a.place_lat, a.place_lng, a.place_address, a.place_confidence,
    a.created_at, a.updated_at,
    CASE
      WHEN a.meta->>'source_kind' = 'ocp_registry' THEN t.meta->>'ocp_retrieved_on'
      ELSE NULL
    END AS ocp_retrieved_on,
    (
      SELECT COUNT(DISTINCT se.device_hash)
      FROM site_evidence se
      WHERE se.award_id = a.id AND se.status = 'published_sighting'
    ) AS community_sightings_devices
"""

_CONTRACT_COLUMNS = """
    c.id, c.award_id, c.supplier_id, c.agency_id, c.value_amount, c.currency, c.signed_at,
    c.status, c.created_at, c.updated_at,
    CASE
      WHEN c.meta->>'source_kind' = 'ocp_registry' THEN t.meta->>'ocp_retrieved_on'
      ELSE NULL
    END AS ocp_retrieved_on
"""

_AWARD_FROM = "awards a JOIN tenders t ON t.id = a.tender_id"
_CONTRACT_FROM = """
    contracts c
    LEFT JOIN awards a ON a.id = c.award_id
    LEFT JOIN tenders t ON t.id = a.tender_id
"""

_SOURCE_PUBLIC_COLUMNS = """
    id, name, jurisdiction, region, category, url, fetch_method, format,
    expected_cadence, health_status, status, ingest_role, created_at, updated_at
"""


class TenderNotFoundError(LookupError):
    pass


class AwardNotFoundError(LookupError):
    pass


class ContractNotFoundError(LookupError):
    pass


def _cadence_seconds(value: timedelta | None) -> float | None:
    if value is None:
        return None
    return value.total_seconds()


def to_public_source(record: SourceRecord) -> PublicSource:
    return PublicSource(
        id=record.id,
        name=record.name,
        url=record.url,
        jurisdiction=record.jurisdiction,
        region=record.region,
        category=record.category,
        format=record.format,
        fetch_method=record.fetch_method,
        status=record.status,
        ingest_role=record.ingest_role,
        health_status=record.health_status,
        expected_cadence=_cadence_seconds(record.expected_cadence),
        created_at=record.created_at,
        updated_at=record.updated_at,
    )


def to_public_party(party: Party) -> PublicParty:
    meta = party.meta or {}
    return PublicParty(
        id=party.id,
        party_type=party.party_type,
        canonical_name=party.canonical_name,
        aliases=party.aliases,
        roles=roles_from_party_meta(party.meta),
        merged_into_id=party.merged_into_id,
        portal_class=(
            meta.get("portal_class") if isinstance(meta.get("portal_class"), str) else None
        ),
        portal_asset_range=(
            meta.get("portal_asset_range")
            if isinstance(meta.get("portal_asset_range"), str)
            else None
        ),
        portal_employee_count=(
            meta.get("portal_employee_count")
            if isinstance(meta.get("portal_employee_count"), str)
            else None
        ),
        created_at=party.created_at,
        updated_at=party.updated_at,
    )


def to_public_flag(flag: Flag) -> PublicFlag:
    return PublicFlag(
        id=flag.id,
        subject_type=flag.subject_type,
        subject_id=flag.subject_id,
        rule=flag.rule,
        severity=flag.severity,
        evidence=flag.evidence,
        status=flag.status,
        created_at=flag.created_at,
        updated_at=flag.updated_at,
    )


def _row_to_public_source(row: Row[Any]) -> PublicSource:
    mapping = row._mapping
    return PublicSource(
        id=mapping["id"],
        name=mapping["name"],
        url=mapping["url"],
        jurisdiction=mapping["jurisdiction"],
        region=mapping["region"],
        category=mapping["category"],
        format=mapping["format"],
        fetch_method=mapping["fetch_method"],
        status=mapping["status"],
        ingest_role=mapping["ingest_role"],
        health_status=mapping["health_status"],
        expected_cadence=_cadence_seconds(mapping["expected_cadence"]),
        created_at=mapping["created_at"],
        updated_at=mapping["updated_at"],
    )


def _row_to_public_party(row: Row[Any]) -> PublicParty:
    mapping = row._mapping
    raw_meta = mapping.get("meta")
    meta: dict[str, Any] = raw_meta if isinstance(raw_meta, dict) else {}
    return PublicParty(
        id=mapping["id"],
        party_type=mapping["party_type"],
        canonical_name=mapping["canonical_name"],
        aliases=list(mapping["aliases"] or []),
        roles=roles_from_party_meta(meta),
        merged_into_id=mapping["merged_into_id"],
        portal_class=(
            meta.get("portal_class") if isinstance(meta.get("portal_class"), str) else None
        ),
        portal_asset_range=(
            meta.get("portal_asset_range")
            if isinstance(meta.get("portal_asset_range"), str)
            else None
        ),
        portal_employee_count=(
            meta.get("portal_employee_count")
            if isinstance(meta.get("portal_employee_count"), str)
            else None
        ),
        created_at=mapping["created_at"],
        updated_at=mapping["updated_at"],
    )


def _row_to_tender(row: Row[Any]) -> PublicTender:
    m = row._mapping
    return PublicTender(
        id=m["id"],
        ocid=m["ocid"],
        agency_id=m["agency_id"],
        title=m["title"],
        method=m["method"],
        value_amount=m["value_amount"],
        currency=m["currency"],
        bidding_opens_at=m["bidding_opens_at"],
        bidding_closes_at=m["bidding_closes_at"],
        state_code=m.get("state_code"),
        lga=m.get("lga"),
        fiscal_year=m.get("fiscal_year"),
        ocp_retrieved_on=m.get("ocp_retrieved_on"),
        portal_status=m.get("portal_status"),
        publication_date=m.get("publication_date"),
        portal_class=m.get("portal_class"),
        created_at=m["created_at"],
        updated_at=m["updated_at"],
    )


def _row_to_award(row: Row[Any]) -> PublicAward:
    m = row._mapping
    devices = int(m.get("community_sightings_devices") or 0)
    sightings = sightings_public_fields(devices)
    lat = m.get("place_lat")
    lng = m.get("place_lng")
    return PublicAward(
        id=m["id"],
        tender_id=m["tender_id"],
        supplier_id=m["supplier_id"],
        value_amount=m["value_amount"],
        currency=m["currency"],
        awarded_at=m["awarded_at"],
        ocp_retrieved_on=m.get("ocp_retrieved_on"),
        place_lat=float(lat) if lat is not None else None,
        place_lng=float(lng) if lng is not None else None,
        place_address=m.get("place_address"),
        place_confidence=m.get("place_confidence") or "unknown",
        community_sightings_devices=sightings["community_sightings_devices"],
        corroborated_sightings=sightings["corroborated_sightings"],
        community_sightings_label=sightings["community_sightings_label"],
        created_at=m["created_at"],
        updated_at=m["updated_at"],
    )


def _row_to_contract(row: Row[Any]) -> PublicContract:
    m = row._mapping
    return PublicContract(
        id=m["id"],
        award_id=m["award_id"],
        supplier_id=m["supplier_id"],
        agency_id=m["agency_id"],
        value_amount=m["value_amount"],
        currency=m["currency"],
        signed_at=m["signed_at"],
        status=m["status"],
        ocp_retrieved_on=m.get("ocp_retrieved_on"),
        created_at=m["created_at"],
        updated_at=m["updated_at"],
    )


def _public_sources_where(
    *,
    status: SourceStatus | None,
    state: str | None = None,
) -> tuple[str, dict[str, Any]]:
    from naijaledger.finance.geo import normalize_state_code, state_name_for_code

    clauses = ["1 = 1"]
    params: dict[str, Any] = {}
    if status is not None:
        clauses.append("status = :status")
        params["status"] = status
    if state is not None and state.strip():
        code = normalize_state_code(state.strip())
        if code is not None:
            name = state_name_for_code(code) or code
            # Exact code or exact region name only — avoid "Niger" matching "Nigeria".
            clauses.append("(upper(region) = :state_code OR lower(region) = lower(:state_name))")
            params["state_code"] = code
            params["state_name"] = name
    return " AND ".join(clauses), params


def list_public_sources(
    connection: Connection,
    *,
    status: SourceStatus | None,
    limit: int,
    offset: int,
    state: str | None = None,
) -> list[PublicSource]:
    where_sql, params = _public_sources_where(status=status, state=state)
    params = {**params, "limit": limit, "offset": offset}
    rows = connection.execute(
        text(
            f"""
            SELECT {_SOURCE_PUBLIC_COLUMNS}
            FROM sources
            WHERE {where_sql}
            ORDER BY created_at DESC
            LIMIT :limit OFFSET :offset
            """
        ),
        params,
    ).all()
    return [_row_to_public_source(row) for row in rows]


def count_public_sources(
    connection: Connection,
    *,
    status: SourceStatus | None,
    state: str | None = None,
) -> int:
    where_sql, params = _public_sources_where(status=status, state=state)
    row = connection.execute(
        text(f"SELECT count(*) AS n FROM sources WHERE {where_sql}"),
        params,
    ).one()
    return int(row.n)


def get_public_source(connection: Connection, source_id: UUID) -> PublicSource:
    return to_public_source(get_source(connection, source_id))


def _public_parties_where(
    *,
    party_type: str | None,
    q: str | None,
) -> tuple[str, dict[str, Any]]:
    clauses = ["1 = 1"]
    params: dict[str, Any] = {}
    if party_type is not None:
        clauses.append("party_type = :party_type")
        params["party_type"] = party_type
    if q is not None and q.strip():
        clauses.append("canonical_name ILIKE :q")
        params["q"] = f"%{q.strip()}%"
    return " AND ".join(clauses), params


def list_public_parties(
    connection: Connection,
    *,
    party_type: str | None,
    q: str | None,
    limit: int,
    offset: int,
) -> list[PublicParty]:
    where_sql, params = _public_parties_where(party_type=party_type, q=q)
    params = {**params, "limit": limit, "offset": offset}
    rows = connection.execute(
        text(
            f"""
            SELECT {_PARTY_PUBLIC_COLUMNS}
            FROM parties
            WHERE {where_sql}
            ORDER BY created_at ASC
            LIMIT :limit OFFSET :offset
            """
        ),
        params,
    ).all()
    return [_row_to_public_party(row) for row in rows]


def count_public_parties(
    connection: Connection,
    *,
    party_type: str | None,
    q: str | None,
) -> int:
    where_sql, params = _public_parties_where(party_type=party_type, q=q)
    row = connection.execute(
        text(f"SELECT count(*) AS n FROM parties WHERE {where_sql}"),
        params,
    ).one()
    return int(row.n)


def get_public_party(connection: Connection, party_id: UUID) -> PublicParty:
    return to_public_party(get_party(connection, party_id))


def _public_tenders_where(
    *,
    state: str | None = None,
    lga: str | None = None,
    year: int | None = None,
) -> tuple[str, dict[str, Any]]:
    from naijaledger.finance.geo import normalize_state_code

    clauses = ["1 = 1"]
    params: dict[str, Any] = {}
    if state is not None and state.strip():
        code = normalize_state_code(state.strip())
        if code is not None:
            clauses.append("state_code = :state_code")
            params["state_code"] = code
    if lga is not None and lga.strip():
        clauses.append("lga ILIKE :lga")
        params["lga"] = f"%{lga.strip()}%"
    if year is not None:
        clauses.append("fiscal_year = :year")
        params["year"] = year
    return " AND ".join(clauses), params


def list_public_tenders(
    connection: Connection,
    *,
    limit: int,
    offset: int,
    state: str | None = None,
    lga: str | None = None,
    year: int | None = None,
) -> list[PublicTender]:
    where_sql, params = _public_tenders_where(state=state, lga=lga, year=year)
    params = {**params, "limit": limit, "offset": offset}
    rows = connection.execute(
        text(
            f"""
            SELECT {_TENDER_COLUMNS}
            FROM tenders
            WHERE {where_sql}
            ORDER BY created_at ASC
            LIMIT :limit OFFSET :offset
            """
        ),
        params,
    ).all()
    return [_row_to_tender(row) for row in rows]


def count_public_tenders(
    connection: Connection,
    *,
    state: str | None = None,
    lga: str | None = None,
    year: int | None = None,
) -> int:
    where_sql, params = _public_tenders_where(state=state, lga=lga, year=year)
    row = connection.execute(
        text(f"SELECT count(*) AS n FROM tenders WHERE {where_sql}"),
        params,
    ).one()
    return int(row.n)


def list_public_facets(
    connection: Connection,
    *,
    state: str | None = None,
) -> dict[str, Any]:
    from naijaledger.finance.geo import list_known_states_by_display_name

    state_code = state.strip().upper() if state and state.strip() else None

    years = [
        int(row[0])
        for row in connection.execute(
            text(
                """
                SELECT DISTINCT fiscal_year FROM tenders
                WHERE fiscal_year IS NOT NULL
                ORDER BY fiscal_year DESC
                """
            )
        ).all()
    ]
    lga_sql = """
        SELECT DISTINCT lga FROM tenders
        WHERE lga IS NOT NULL
    """
    lga_params: dict[str, Any] = {}
    if state_code is not None:
        lga_sql += " AND state_code = :state"
        lga_params["state"] = state_code
    lga_sql += " ORDER BY lga LIMIT 200"
    # Stable A–Z by label (SQL ORDER BY is locale-dependent; casefold matches product rule).
    lgas = sorted(
        (str(row[0]) for row in connection.execute(text(lga_sql), lga_params).all()),
        key=str.casefold,
    )
    # Always A–Z by display name — never promote used/demo states (e.g. Ekiti) to the top.
    states = [{"code": code, "name": name} for code, name in list_known_states_by_display_name()]
    return {"states": states, "years": years, "lgas": lgas}


def list_public_map_states(
    connection: Connection,
    *,
    year: int | None = None,
) -> list[PublicMapState]:
    """Centroid rows for all known states with tender/flag aggregates (spec 0035)."""
    from naijaledger.finance.centroids import STATE_CENTROIDS
    from naijaledger.finance.geo import list_known_state_codes

    year_clause = ""
    params: dict[str, Any] = {}
    if year is not None:
        year_clause = " AND fiscal_year = :year"
        params["year"] = year

    tender_rows = connection.execute(
        text(
            f"""
            SELECT state_code,
                   COALESCE(SUM(value_amount), 0) AS contract_volume,
                   COUNT(*) AS tender_count,
                   COUNT(*) FILTER (
                     WHERE meta->>'source_kind' = 'ocp_registry'
                   ) AS ocp_archive_tender_count,
                   MIN(meta->>'ocp_retrieved_on') FILTER (
                     WHERE meta->>'source_kind' = 'ocp_registry'
                       AND meta->>'ocp_retrieved_on' IS NOT NULL
                   ) AS ocp_retrieved_on_min,
                   MAX(meta->>'ocp_retrieved_on') FILTER (
                     WHERE meta->>'source_kind' = 'ocp_registry'
                       AND meta->>'ocp_retrieved_on' IS NOT NULL
                   ) AS ocp_retrieved_on_max
            FROM tenders
            WHERE state_code IS NOT NULL{year_clause}
            GROUP BY state_code
            """
        ),
        params,
    ).all()
    by_code: dict[str, tuple[int, int, int, str | None, str | None]] = {
        str(row.state_code): (
            int(row.contract_volume),
            int(row.tender_count),
            int(row.ocp_archive_tender_count),
            row.ocp_retrieved_on_min,
            row.ocp_retrieved_on_max,
        )
        for row in tender_rows
    }

    flag_params: dict[str, Any] = {}
    flag_year = ""
    if year is not None:
        flag_year = " AND t.fiscal_year = :year"
        flag_params["year"] = year
    flag_rows = connection.execute(
        text(
            f"""
            SELECT t.state_code, COUNT(*) AS open_flag_count
            FROM flags f
            JOIN tenders t ON t.id = f.subject_id
            WHERE f.status = 'open'
              AND f.subject_type = 'tender'
              AND t.state_code IS NOT NULL{flag_year}
            GROUP BY t.state_code
            """
        ),
        flag_params,
    ).all()
    flags_by_code = {str(row.state_code): int(row.open_flag_count) for row in flag_rows}

    states: list[PublicMapState] = []
    for code in list_known_state_codes():
        name, lat, lng = STATE_CENTROIDS[code]
        volume, tender_count, ocp_count, ocp_min, ocp_max = by_code.get(code, (0, 0, 0, None, None))
        open_flags = flags_by_code.get(code, 0)
        density = (open_flags / tender_count) if tender_count > 0 else 0.0
        states.append(
            PublicMapState(
                id=code,
                name=name,
                lat=lat,
                lng=lng,
                contract_volume=volume,
                tender_count=tender_count,
                open_flag_count=open_flags,
                anomaly_density=round(density, 4),
                ocp_archive_tender_count=ocp_count,
                ocp_retrieved_on_min=ocp_min,
                ocp_retrieved_on_max=ocp_max,
            )
        )
    return states


def get_public_tender(connection: Connection, tender_id: UUID) -> PublicTender:
    try:
        row = connection.execute(
            text(f"SELECT {_TENDER_COLUMNS} FROM tenders WHERE id = :id"),
            {"id": tender_id},
        ).one()
    except NoResultFound as exc:
        raise TenderNotFoundError(str(tender_id)) from exc
    return _row_to_tender(row)


def get_public_award(connection: Connection, award_id: UUID) -> PublicAward:
    try:
        row = connection.execute(
            text(f"SELECT {_AWARD_COLUMNS} FROM {_AWARD_FROM} WHERE a.id = :id"),
            {"id": award_id},
        ).one()
    except NoResultFound as exc:
        raise AwardNotFoundError(str(award_id)) from exc
    return _row_to_award(row)


def _public_awards_where(
    *,
    tender_id: UUID | None = None,
    supplier_id: UUID | None = None,
) -> tuple[str, dict[str, Any]]:
    clauses = ["1 = 1"]
    params: dict[str, Any] = {}
    if tender_id is not None:
        clauses.append("a.tender_id = :tender_id")
        params["tender_id"] = tender_id
    if supplier_id is not None:
        clauses.append("a.supplier_id = :supplier_id")
        params["supplier_id"] = supplier_id
    return " AND ".join(clauses), params


def list_public_awards(
    connection: Connection,
    *,
    limit: int,
    offset: int,
    tender_id: UUID | None = None,
    supplier_id: UUID | None = None,
) -> list[PublicAward]:
    where_sql, params = _public_awards_where(tender_id=tender_id, supplier_id=supplier_id)
    params = {**params, "limit": limit, "offset": offset}
    rows = connection.execute(
        text(
            f"""
            SELECT {_AWARD_COLUMNS}
            FROM {_AWARD_FROM}
            WHERE {where_sql}
            ORDER BY a.awarded_at ASC NULLS LAST, a.created_at ASC, a.id ASC
            LIMIT :limit OFFSET :offset
            """
        ),
        params,
    ).all()
    return [_row_to_award(row) for row in rows]


def count_public_awards(
    connection: Connection,
    *,
    tender_id: UUID | None = None,
    supplier_id: UUID | None = None,
) -> int:
    where_sql, params = _public_awards_where(tender_id=tender_id, supplier_id=supplier_id)
    row = connection.execute(
        text(f"SELECT count(*) AS n FROM {_AWARD_FROM} WHERE {where_sql}"),
        params,
    ).one()
    return int(row.n)


def _row_to_payment(row: Row[Any]) -> PublicPayment:
    m = row._mapping
    return PublicPayment(
        id=m["id"],
        contract_id=m["contract_id"],
        agency_id=m["agency_id"],
        beneficiary_id=m["beneficiary_id"],
        amount=m["amount"],
        currency=m["currency"],
        paid_at=m["paid_at"],
        purpose=m["purpose"],
        source_ref=m["source_ref"] if "source_ref" in m else None,
        created_at=m["created_at"],
        updated_at=m["updated_at"],
    )


class PaymentNotFoundError(LookupError):
    pass


_PAYMENT_PUBLIC_COLUMNS = """
    id, contract_id, agency_id, beneficiary_id, amount, currency,
    paid_at, purpose, source_ref, created_at, updated_at
"""


def _public_payments_where(
    *,
    agency_id: UUID | None = None,
    beneficiary_id: UUID | None = None,
    q: str | None = None,
    source_ref_prefix: str | None = None,
) -> tuple[str, dict[str, Any]]:
    clauses = ["1 = 1"]
    params: dict[str, Any] = {}
    if agency_id is not None:
        clauses.append("agency_id = :agency_id")
        params["agency_id"] = agency_id
    if beneficiary_id is not None:
        clauses.append("beneficiary_id = :beneficiary_id")
        params["beneficiary_id"] = beneficiary_id
    if q is not None and q.strip():
        clauses.append("purpose ILIKE :q")
        params["q"] = f"%{q.strip()}%"
    if source_ref_prefix is not None and source_ref_prefix.strip():
        # Escape LIKE metacharacters so the filter is a literal prefix match.
        literal = (
            source_ref_prefix.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        )
        clauses.append("source_ref LIKE :source_ref_prefix ESCAPE '\\'")
        params["source_ref_prefix"] = f"{literal}%"
    return " AND ".join(clauses), params


def list_public_payments(
    connection: Connection,
    *,
    limit: int,
    offset: int,
    agency_id: UUID | None = None,
    beneficiary_id: UUID | None = None,
    q: str | None = None,
    source_ref_prefix: str | None = None,
) -> list[PublicPayment]:
    """Paginated public payments (federal GovSpend rows have null contract_id)."""
    where_sql, params = _public_payments_where(
        agency_id=agency_id,
        beneficiary_id=beneficiary_id,
        q=q,
        source_ref_prefix=source_ref_prefix,
    )
    params = {**params, "limit": limit, "offset": offset}
    rows = connection.execute(
        text(
            f"""
            SELECT {_PAYMENT_PUBLIC_COLUMNS}
            FROM payments
            WHERE {where_sql}
            ORDER BY paid_at DESC NULLS LAST, created_at DESC, id ASC
            LIMIT :limit OFFSET :offset
            """
        ),
        params,
    ).all()
    return [_row_to_payment(row) for row in rows]


def count_public_payments(
    connection: Connection,
    *,
    agency_id: UUID | None = None,
    beneficiary_id: UUID | None = None,
    q: str | None = None,
    source_ref_prefix: str | None = None,
) -> int:
    where_sql, params = _public_payments_where(
        agency_id=agency_id,
        beneficiary_id=beneficiary_id,
        q=q,
        source_ref_prefix=source_ref_prefix,
    )
    row = connection.execute(
        text(f"SELECT count(*) AS n FROM payments WHERE {where_sql}"),
        params,
    ).one()
    return int(row.n)


def list_payment_filter_options(
    connection: Connection,
    *,
    beneficiary_q: str | None = None,
    beneficiary_limit: int = 2000,
) -> PaymentFilterOptions:
    """Distinct payers, recipients, and source prefixes from stored payments only."""
    agency_rows = connection.execute(
        text(
            """
            SELECT DISTINCT p.id, p.canonical_name
            FROM payments pay
            JOIN parties p ON p.id = pay.agency_id
            WHERE btrim(p.canonical_name) <> ''
            ORDER BY p.canonical_name ASC
            """
        ),
    ).all()
    agencies = [
        PaymentFilterParty(id=row.id, name=str(row.canonical_name).strip())
        for row in agency_rows
        if str(row.canonical_name).strip()
    ]

    beneficiary_clauses = [
        "pay.beneficiary_id IS NOT NULL",
        "btrim(p.canonical_name) <> ''",
    ]
    beneficiary_params: dict[str, Any] = {"limit": beneficiary_limit}
    if beneficiary_q is not None and beneficiary_q.strip():
        beneficiary_clauses.append("p.canonical_name ILIKE :beneficiary_q")
        beneficiary_params["beneficiary_q"] = f"%{beneficiary_q.strip()}%"
    beneficiary_where = " AND ".join(beneficiary_clauses)
    beneficiary_rows = connection.execute(
        text(
            f"""
            SELECT DISTINCT p.id, p.canonical_name
            FROM payments pay
            JOIN parties p ON p.id = pay.beneficiary_id
            WHERE {beneficiary_where}
            ORDER BY p.canonical_name ASC
            LIMIT :limit
            """
        ),
        beneficiary_params,
    ).all()
    beneficiaries = [
        PaymentFilterParty(id=row.id, name=str(row.canonical_name).strip())
        for row in beneficiary_rows
        if str(row.canonical_name).strip()
    ]

    prefix_rows = connection.execute(
        text(
            """
            SELECT DISTINCT split_part(source_ref, ':', 1) AS prefix
            FROM payments
            WHERE source_ref IS NOT NULL
              AND position(':' in source_ref) > 1
            ORDER BY prefix ASC
            """
        ),
    ).all()
    source_prefixes = [
        f"{str(row.prefix).strip()}:" for row in prefix_rows if str(row.prefix).strip()
    ]

    return PaymentFilterOptions(
        agencies=agencies,
        beneficiaries=beneficiaries,
        source_prefixes=source_prefixes,
    )


def get_public_payment(connection: Connection, payment_id: UUID) -> PublicPayment:
    row = connection.execute(
        text(
            f"""
            SELECT {_PAYMENT_PUBLIC_COLUMNS}
            FROM payments
            WHERE id = :payment_id
            """
        ),
        {"payment_id": payment_id},
    ).first()
    if row is None:
        raise PaymentNotFoundError(str(payment_id))
    return _row_to_payment(row)


def _list_contracts_for_tender(connection: Connection, tender_id: UUID) -> list[PublicContract]:
    rows = connection.execute(
        text(
            f"""
            SELECT {_CONTRACT_COLUMNS}
            FROM {_CONTRACT_FROM}
            WHERE a.tender_id = :tender_id
            ORDER BY c.signed_at ASC NULLS LAST, c.created_at ASC, c.id ASC
            """
        ),
        {"tender_id": tender_id},
    ).all()
    return [_row_to_contract(row) for row in rows]


def _list_payments_for_tender(connection: Connection, tender_id: UUID) -> list[PublicPayment]:
    rows = connection.execute(
        text(
            """
            SELECT
                p.id, p.contract_id, p.agency_id, p.beneficiary_id, p.amount, p.currency,
                p.paid_at, p.purpose, p.created_at, p.updated_at
            FROM payments p
            JOIN contracts c ON c.id = p.contract_id
            JOIN awards a ON a.id = c.award_id
            WHERE a.tender_id = :tender_id
            ORDER BY p.paid_at ASC NULLS LAST, p.created_at ASC, p.id ASC
            """
        ),
        {"tender_id": tender_id},
    ).all()
    return [_row_to_payment(row) for row in rows]


def _list_journey_awards(connection: Connection, tender_id: UUID) -> list[PublicJourneyAward]:
    rows = connection.execute(
        text(
            """
            SELECT
                a.id, a.awarded_at, a.value_amount, a.currency,
                a.place_lat, a.place_lng, a.place_address, a.place_confidence,
                p.id AS supplier_id, p.canonical_name AS supplier_name,
                p.party_type AS supplier_type, p.meta AS supplier_meta
            FROM awards a
            JOIN parties p ON p.id = a.supplier_id
            WHERE a.tender_id = :tender_id
            ORDER BY a.awarded_at ASC NULLS LAST, a.created_at ASC, a.id ASC
            """
        ),
        {"tender_id": tender_id},
    ).all()
    return [
        PublicJourneyAward(
            id=row.id,
            awarded_at=row.awarded_at,
            value_amount=row.value_amount,
            currency=row.currency,
            place_lat=float(row.place_lat) if row.place_lat is not None else None,
            place_lng=float(row.place_lng) if row.place_lng is not None else None,
            place_address=row.place_address,
            place_confidence=row.place_confidence or "unknown",
            supplier=PublicPartySummary(
                id=row.supplier_id,
                canonical_name=row.supplier_name,
                party_type=row.supplier_type,
                roles=roles_from_party_meta(row.supplier_meta),
            ),
        )
        for row in rows
    ]


_JOURNEY_PROVENANCE_SUBJECT_SQL = """
    (pe.subject_type = 'tender' AND pe.subject_id = :tender_id)
    OR (
        pe.subject_type = 'award'
        AND pe.subject_id IN (
            SELECT id FROM awards WHERE tender_id = :tender_id
        )
    )
    OR (
        pe.subject_type = 'contract'
        AND pe.subject_id IN (
            SELECT c.id
            FROM contracts c
            JOIN awards a ON a.id = c.award_id
            WHERE a.tender_id = :tender_id
        )
    )
    OR (
        pe.subject_type = 'payment'
        AND pe.subject_id IN (
            SELECT p.id
            FROM payments p
            JOIN contracts c ON c.id = p.contract_id
            JOIN awards a ON a.id = c.award_id
            WHERE a.tender_id = :tender_id
        )
    )
"""


def _provenance_from_where(
    connection: Connection,
    *,
    where_sql: str,
    params: dict[str, Any],
) -> PublicJourneyProvenance:
    """Shared document + edge stubs for journey or subject provenance (no archive bytes)."""
    edge_rows = connection.execute(
        text(
            f"""
            SELECT
                pe.id, pe.document_id, pe.extraction_id, pe.method,
                pe.derivation, pe.confidence
            FROM provenance_edges pe
            WHERE {where_sql}
            ORDER BY pe.created_at ASC, pe.id ASC
            """
        ),
        params,
    ).all()
    edges = [
        PublicProvenanceEdgeStub(
            id=row.id,
            document_id=row.document_id,
            extraction_id=row.extraction_id,
            method=row.method,
            derivation=row.derivation,
            confidence=float(row.confidence),
        )
        for row in edge_rows
    ]
    edge_count = len(edges)
    doc_rows = connection.execute(
        text(
            f"""
            SELECT DISTINCT ON (d.id)
                d.id, d.sha256, d.format, d.source_id, d.title,
                s.name AS source_name,
                s.url AS source_catalog_url,
                fr.url AS fetch_url,
                fr.requested_at AS fetched_at,
                (d.archive_key IS NOT NULL AND btrim(d.archive_key) <> '') AS archive_available
            FROM provenance_edges pe
            JOIN documents d ON d.id = pe.document_id
            JOIN sources s ON s.id = d.source_id
            LEFT JOIN fetch_records fr ON fr.id = d.first_fetch_id
            WHERE {where_sql}
            ORDER BY d.id
            """
        ),
        params,
    ).all()
    documents = [
        PublicJourneyDocument(
            id=row.id,
            sha256=row.sha256,
            format=row.format,
            source_id=row.source_id,
            source_name=row.source_name,
            title=_document_title(row.title),
            archive_available=bool(row.archive_available),
            source_url=_public_source_url(
                fetch_url=row.fetch_url,
                source_url=row.source_catalog_url,
            ),
            fetched_at=row.fetched_at,
        )
        for row in doc_rows
    ]
    return PublicJourneyProvenance(
        edge_count=edge_count,
        status="present" if edge_count > 0 else "missing",
        documents=documents,
        edges=edges,
    )


def _journey_provenance(connection: Connection, tender_id: UUID) -> PublicJourneyProvenance:
    """Edges for tender + its awards/contracts/payments; documents deduped (no archive bytes)."""
    return _provenance_from_where(
        connection,
        where_sql=_JOURNEY_PROVENANCE_SUBJECT_SQL,
        params={"tender_id": tender_id},
    )


_SUBJECT_PROVENANCE_TYPES = frozenset({"tender", "award", "party", "payment"})


def get_public_subject_provenance(
    connection: Connection,
    *,
    subject_type: str,
    subject_id: UUID,
) -> PublicSubjectProvenance:
    """Edges for one canonical subject. Zero edges → status=missing (never invent)."""
    if subject_type not in _SUBJECT_PROVENANCE_TYPES:
        raise ValueError(f"unsupported subject_type: {subject_type}")

    if subject_type == "tender":
        get_public_tender(connection, subject_id)
    elif subject_type == "award":
        get_public_award(connection, subject_id)
    elif subject_type == "party":
        get_public_party(connection, subject_id)
    elif subject_type == "payment":
        get_public_payment(connection, subject_id)
    else:
        raise ValueError(f"unsupported subject_type: {subject_type}")

    base = _provenance_from_where(
        connection,
        where_sql="pe.subject_type = :subject_type AND pe.subject_id = :subject_id",
        params={"subject_type": subject_type, "subject_id": subject_id},
    )
    return PublicSubjectProvenance(
        subject_type=subject_type,
        subject_id=subject_id,
        edge_count=base.edge_count,
        status=base.status,
        documents=base.documents,
        edges=base.edges,
    )


class BudgetLineNotFoundError(LookupError):
    pass


def document_slug_from_url(url: str | None) -> str | None:
    """Last meaningful fetch-path segment. Strip a trailing download. Never invent."""
    if not isinstance(url, str):
        return None
    trimmed = url.strip()
    if not trimmed:
        return None
    path = trimmed.split("?", 1)[0].rstrip("/")
    parts = [part for part in path.split("/") if part]
    if parts and parts[-1].lower() == "download":
        parts = parts[:-1]
    if not parts:
        return None
    slug = parts[-1].strip()
    return slug or None


_BUDGET_LINE_SELECT = """
    bl.id, bl.fiscal_year, bl.agency_id, p.canonical_name AS agency_name,
    bl.code, bl.description, bl.allocated_amount, bl.revised_amount,
    bl.released_amount, bl.utilised_amount, bl.currency, bl.jurisdiction,
    bl.region, bl.created_at, bl.updated_at,
    src.source_id, src.source_name,
    bl.meta->>'row_class' AS row_class
"""

_BUDGET_LINE_FROM = """
    FROM budget_lines bl
    LEFT JOIN parties p ON p.id = bl.agency_id
    LEFT JOIN LATERAL (
        SELECT d.source_id, s.name AS source_name
        FROM provenance_edges pe
        JOIN documents d ON d.id = pe.document_id
        JOIN sources s ON s.id = d.source_id
        WHERE pe.subject_type = 'budget_line' AND pe.subject_id = bl.id
        ORDER BY pe.created_at ASC, pe.id ASC
        LIMIT 1
    ) src ON true
"""

_DOCUMENT_SLUG_SQL = """
    CASE
        WHEN fr.url ~* '/download/?$' THEN
            regexp_replace(regexp_replace(fr.url, '/download/?$', '', 'i'), '^.*/', '')
        ELSE
            regexp_replace(rtrim(fr.url, '/'), '^.*/', '')
    END
"""


def _row_to_budget_line(row: Row[Any]) -> PublicBudgetLine:
    mapping = row._mapping
    name = mapping["agency_name"]
    agency_name = name.strip() if isinstance(name, str) and name.strip() else None
    source_name = mapping["source_name"]
    return PublicBudgetLine(
        id=mapping["id"],
        fiscal_year=mapping["fiscal_year"],
        agency_id=mapping["agency_id"],
        agency_name=agency_name,
        code=mapping["code"],
        description=mapping["description"],
        allocated_amount=mapping["allocated_amount"],
        revised_amount=mapping["revised_amount"],
        released_amount=mapping["released_amount"],
        utilised_amount=mapping["utilised_amount"],
        currency=mapping["currency"],
        jurisdiction=mapping["jurisdiction"],
        region=mapping["region"],
        source_id=mapping["source_id"],
        source_name=source_name.strip()
        if isinstance(source_name, str) and source_name.strip()
        else None,
        row_class=_public_row_class(mapping.get("row_class")),
        created_at=mapping["created_at"],
        updated_at=mapping["updated_at"],
    )


def _public_row_class(
    value: object,
) -> Literal["leaf", "parent", "total", "unclassified"] | None:
    if value == "leaf" or value == "parent" or value == "total" or value == "unclassified":
        return value
    return None


def _public_budget_lines_where(
    *,
    q: str | None = None,
    year: int | None = None,
    agency_id: UUID | None = None,
    jurisdiction: str | None = None,
    document: str | None = None,
    source_id: UUID | None = None,
    row_class: str | None = None,
) -> tuple[str, dict[str, Any]]:
    clauses = [
        "COALESCE(bl.meta->>'status', '') = 'active'",
        "COALESCE(bl.meta->>'document_role', '') = 'authoritative'",
    ]
    if row_class is not None and row_class.strip():
        clauses.append("COALESCE(bl.meta->>'row_class', '') = :row_class")
        params_row_class = row_class.strip()
    else:
        params_row_class = None
    params: dict[str, Any] = {}
    if params_row_class is not None:
        params["row_class"] = params_row_class
    if q is not None and q.strip():
        clauses.append("(bl.code ILIKE :q OR bl.description ILIKE :q)")
        params["q"] = f"%{q.strip()}%"
    if year is not None:
        clauses.append("bl.fiscal_year = :year")
        params["year"] = year
    if agency_id is not None:
        clauses.append("bl.agency_id = :agency_id")
        params["agency_id"] = agency_id
    clauses.append("bl.jurisdiction = :jurisdiction")
    params["jurisdiction"] = (
        jurisdiction.strip() if jurisdiction is not None and jurisdiction.strip() else "federal"
    )
    if source_id is not None:
        clauses.append(
            """
            EXISTS (
                SELECT 1
                FROM provenance_edges pe
                JOIN documents d ON d.id = pe.document_id
                WHERE pe.subject_type = 'budget_line'
                  AND pe.subject_id = bl.id
                  AND d.source_id = :source_id
            )
            """
        )
        params["source_id"] = source_id
    if document is not None and document.strip():
        clauses.append(
            f"""
            EXISTS (
                SELECT 1
                FROM provenance_edges pe
                JOIN documents d ON d.id = pe.document_id
                JOIN fetch_records fr ON fr.id = d.first_fetch_id
                WHERE pe.subject_type = 'budget_line'
                  AND pe.subject_id = bl.id
                  AND {_DOCUMENT_SLUG_SQL} = :document
            )
            """
        )
        params["document"] = document.strip()
    return " AND ".join(clauses), params


def count_public_budget_lines(
    connection: Connection,
    *,
    q: str | None = None,
    year: int | None = None,
    agency_id: UUID | None = None,
    jurisdiction: str | None = None,
    document: str | None = None,
    source_id: UUID | None = None,
    row_class: str | None = None,
) -> int:
    where_sql, params = _public_budget_lines_where(
        q=q,
        year=year,
        agency_id=agency_id,
        jurisdiction=jurisdiction,
        document=document,
        source_id=source_id,
        row_class=row_class,
    )
    row = connection.execute(
        text(f"SELECT count(*) AS n FROM budget_lines bl WHERE {where_sql}"),
        params,
    ).one()
    return int(row.n)


def list_public_budget_lines(
    connection: Connection,
    *,
    limit: int,
    offset: int,
    q: str | None = None,
    year: int | None = None,
    agency_id: UUID | None = None,
    jurisdiction: str | None = None,
    document: str | None = None,
    source_id: UUID | None = None,
    row_class: str | None = None,
) -> list[PublicBudgetLine]:
    where_sql, params = _public_budget_lines_where(
        q=q,
        year=year,
        agency_id=agency_id,
        jurisdiction=jurisdiction,
        document=document,
        source_id=source_id,
        row_class=row_class,
    )
    params = {**params, "limit": limit, "offset": offset}
    rows = connection.execute(
        text(
            f"""
            SELECT {_BUDGET_LINE_SELECT}
            {_BUDGET_LINE_FROM}
            WHERE {where_sql}
            ORDER BY bl.fiscal_year DESC, p.canonical_name ASC NULLS LAST, bl.code ASC, bl.id ASC
            LIMIT :limit OFFSET :offset
            """
        ),
        params,
    ).all()
    return [_row_to_budget_line(row) for row in rows]


def get_public_budget_line(connection: Connection, budget_line_id: UUID) -> PublicBudgetLine:
    row = connection.execute(
        text(
            f"""
            SELECT {_BUDGET_LINE_SELECT}
            {_BUDGET_LINE_FROM}
            WHERE bl.id = :budget_line_id
            """
        ),
        {"budget_line_id": budget_line_id},
    ).first()
    if row is None:
        raise BudgetLineNotFoundError(str(budget_line_id))
    return _row_to_budget_line(row)


def get_public_budget_line_provenance(
    connection: Connection,
    budget_line_id: UUID,
) -> PublicBudgetLineProvenance:
    get_public_budget_line(connection, budget_line_id)
    base = _provenance_from_where(
        connection,
        where_sql="pe.subject_type = :subject_type AND pe.subject_id = :subject_id",
        params={"subject_type": "budget_line", "subject_id": budget_line_id},
    )
    edge_rows = connection.execute(
        text(
            """
            SELECT
                pe.id, pe.document_id, pe.extraction_id, pe.method,
                pe.derivation, pe.confidence, pe.page
            FROM provenance_edges pe
            WHERE pe.subject_type = :subject_type AND pe.subject_id = :subject_id
            ORDER BY pe.created_at ASC, pe.id ASC
            """
        ),
        {"subject_type": "budget_line", "subject_id": budget_line_id},
    ).all()
    edges = [
        PublicBudgetLineProvenanceEdge(
            id=row.id,
            document_id=row.document_id,
            extraction_id=row.extraction_id,
            method=row.method,
            derivation=row.derivation,
            confidence=float(row.confidence),
            page=row.page,
        )
        for row in edge_rows
    ]
    return PublicBudgetLineProvenance(
        subject_type="budget_line",
        subject_id=budget_line_id,
        edge_count=len(edges),
        status="present" if edges else "missing",
        documents=base.documents,
        edges=edges,
    )


def get_public_tender_journey(connection: Connection, tender_id: UUID) -> PublicTenderJourney:
    tender = get_public_tender(connection, tender_id)
    agency_party = get_public_party(connection, tender.agency_id)
    agency = PublicPartySummary(
        id=agency_party.id,
        canonical_name=agency_party.canonical_name,
        party_type=agency_party.party_type,
        roles=agency_party.roles,
    )
    return PublicTenderJourney(
        tender=tender,
        agency=agency,
        awards=_list_journey_awards(connection, tender_id),
        contracts=_list_contracts_for_tender(connection, tender_id),
        payments=_list_payments_for_tender(connection, tender_id),
        provenance=_journey_provenance(connection, tender_id),
    )


def get_public_contract(connection: Connection, contract_id: UUID) -> PublicContract:
    try:
        row = connection.execute(
            text(f"SELECT {_CONTRACT_COLUMNS} FROM {_CONTRACT_FROM} WHERE c.id = :id"),
            {"id": contract_id},
        ).one()
    except NoResultFound as exc:
        raise ContractNotFoundError(str(contract_id)) from exc
    return _row_to_contract(row)


def list_public_open_flags(
    connection: Connection,
    *,
    limit: int,
    offset: int = 0,
) -> list[PublicFlag]:
    from naijaledger.anomaly.service import list_open_flags

    return [
        to_public_flag(flag) for flag in list_open_flags(connection, limit=limit, offset=offset)
    ]


def count_public_open_flags(connection: Connection) -> int:
    row = connection.execute(
        text("SELECT count(*) AS n FROM flags WHERE status = 'open'"),
    ).one()
    return int(row.n)


def get_public_open_flag(connection: Connection, flag_id: UUID) -> PublicFlag:
    flag = get_flag(connection, flag_id)
    if flag.status != "open":
        raise FlagNotFoundError(str(flag_id))
    return to_public_flag(flag)
