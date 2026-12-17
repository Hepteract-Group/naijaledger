from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.engine import Connection

from naijaledger.api.deps import get_connection
from naijaledger.api.pagination import DEFAULT_LIMIT, LimitQuery, OffsetQuery, page_response
from naijaledger.api.queries import (
    AwardNotFoundError,
    count_public_awards,
    get_public_award,
    get_public_subject_provenance,
    list_public_awards,
)
from naijaledger.api.schemas import Page, PublicAward, PublicSubjectProvenance

router = APIRouter(tags=["awards"])


@router.get("/awards", response_model=Page[PublicAward])
def list_awards_endpoint(
    connection: Annotated[Connection, Depends(get_connection)],
    limit: LimitQuery = DEFAULT_LIMIT,
    offset: OffsetQuery = 0,
    tender_id: Annotated[
        UUID | None,
        Query(description="Filter awards for this tender"),
    ] = None,
    supplier_id: Annotated[
        UUID | None,
        Query(description="Filter awards for this supplier party"),
    ] = None,
) -> Page[PublicAward]:
    items = list_public_awards(
        connection,
        limit=limit,
        offset=offset,
        tender_id=tender_id,
        supplier_id=supplier_id,
    )
    total = count_public_awards(
        connection,
        tender_id=tender_id,
        supplier_id=supplier_id,
    )
    return page_response(items, limit=limit, offset=offset, total=total)


@router.get(
    "/awards/{award_id}/provenance",
    response_model=PublicSubjectProvenance,
    summary="Provenance edges for one award",
    description=(
        "Live document/extraction citation for an award. "
        "Zero edges return status=missing (never invent). "
        "No public archive byte download or signed URL in this route."
    ),
)
def get_award_provenance_endpoint(
    award_id: UUID,
    connection: Annotated[Connection, Depends(get_connection)],
) -> PublicSubjectProvenance:
    try:
        return get_public_subject_provenance(
            connection,
            subject_type="award",
            subject_id=award_id,
        )
    except AwardNotFoundError as exc:
        raise HTTPException(status_code=404, detail="award not found") from exc


@router.get("/awards/{award_id}", response_model=PublicAward)
def get_award_endpoint(
    award_id: UUID,
    connection: Annotated[Connection, Depends(get_connection)],
) -> PublicAward:
    try:
        return get_public_award(connection, award_id)
    except AwardNotFoundError as exc:
        raise HTTPException(status_code=404, detail="award not found") from exc
