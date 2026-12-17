from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.engine import Connection

from naijaledger.api.deps import get_connection
from naijaledger.api.pagination import DEFAULT_LIMIT, LimitQuery, OffsetQuery, page_response
from naijaledger.api.queries import (
    TenderNotFoundError,
    count_public_tenders,
    get_public_subject_provenance,
    get_public_tender,
    get_public_tender_journey,
    list_public_tenders,
)
from naijaledger.api.schemas import (
    Page,
    PublicSubjectProvenance,
    PublicTender,
    PublicTenderJourney,
)

router = APIRouter(tags=["tenders"])


@router.get("/tenders", response_model=Page[PublicTender])
def list_tenders_endpoint(
    connection: Annotated[Connection, Depends(get_connection)],
    limit: LimitQuery = DEFAULT_LIMIT,
    offset: OffsetQuery = 0,
    state: Annotated[str | None, Query(description="Two-letter state code, e.g. EK")] = None,
    lga: Annotated[str | None, Query(description="LGA name contains (ILIKE)")] = None,
    year: Annotated[int | None, Query(ge=1900, le=2100, description="Fiscal year")] = None,
) -> Page[PublicTender]:
    items = list_public_tenders(
        connection,
        limit=limit,
        offset=offset,
        state=state,
        lga=lga,
        year=year,
    )
    total = count_public_tenders(connection, state=state, lga=lga, year=year)
    return page_response(items, limit=limit, offset=offset, total=total)


@router.get(
    "/tenders/{tender_id}/journey",
    response_model=PublicTenderJourney,
    summary="Allocation journey for one tender",
    description=(
        "Agency summary, awards with supplier names, contracts/payments "
        "(empty arrays when none), and provenance document stubs. "
        "Does not expose party identifiers or address (spec 0023 PII)."
    ),
)
def get_tender_journey_endpoint(
    tender_id: UUID,
    connection: Annotated[Connection, Depends(get_connection)],
) -> PublicTenderJourney:
    try:
        return get_public_tender_journey(connection, tender_id)
    except TenderNotFoundError as exc:
        raise HTTPException(status_code=404, detail="tender not found") from exc


@router.get(
    "/tenders/{tender_id}/provenance",
    response_model=PublicSubjectProvenance,
    summary="Provenance edges for one tender",
    description=(
        "Live document/extraction citation for a tender. "
        "Zero edges return status=missing (never invent). "
        "No public archive byte download or signed URL in this route."
    ),
)
def get_tender_provenance_endpoint(
    tender_id: UUID,
    connection: Annotated[Connection, Depends(get_connection)],
) -> PublicSubjectProvenance:
    try:
        return get_public_subject_provenance(
            connection,
            subject_type="tender",
            subject_id=tender_id,
        )
    except TenderNotFoundError as exc:
        raise HTTPException(status_code=404, detail="tender not found") from exc


@router.get("/tenders/{tender_id}", response_model=PublicTender)
def get_tender_endpoint(
    tender_id: UUID,
    connection: Annotated[Connection, Depends(get_connection)],
) -> PublicTender:
    try:
        return get_public_tender(connection, tender_id)
    except TenderNotFoundError as exc:
        raise HTTPException(status_code=404, detail="tender not found") from exc
