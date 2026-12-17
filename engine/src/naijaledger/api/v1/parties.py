from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.engine import Connection

from naijaledger.api.deps import get_connection
from naijaledger.api.pagination import DEFAULT_LIMIT, LimitQuery, OffsetQuery, page_response
from naijaledger.api.queries import (
    count_public_parties,
    get_public_party,
    get_public_subject_provenance,
    list_public_parties,
)
from naijaledger.api.schemas import Page, PublicParty, PublicSubjectProvenance
from naijaledger.finance.service import PartyNotFoundError

router = APIRouter(tags=["parties"])

PartyTypeFilter = Literal["company", "person", "agency"]


@router.get("/parties", response_model=Page[PublicParty])
def list_parties_endpoint(
    connection: Annotated[Connection, Depends(get_connection)],
    party_type: Annotated[PartyTypeFilter | None, Query()] = None,
    q: Annotated[str | None, Query(description="ILIKE filter on canonical_name")] = None,
    limit: LimitQuery = DEFAULT_LIMIT,
    offset: OffsetQuery = 0,
) -> Page[PublicParty]:
    items = list_public_parties(
        connection,
        party_type=party_type,
        q=q,
        limit=limit,
        offset=offset,
    )
    total = count_public_parties(connection, party_type=party_type, q=q)
    return page_response(items, limit=limit, offset=offset, total=total)


@router.get(
    "/parties/{party_id}/provenance",
    response_model=PublicSubjectProvenance,
    summary="Provenance edges for one party",
    description=(
        "Live document/extraction citation for a party. "
        "Zero edges return status=missing (never invent). "
        "No public archive byte download or signed URL in this route."
    ),
)
def get_party_provenance_endpoint(
    party_id: UUID,
    connection: Annotated[Connection, Depends(get_connection)],
) -> PublicSubjectProvenance:
    try:
        return get_public_subject_provenance(
            connection,
            subject_type="party",
            subject_id=party_id,
        )
    except PartyNotFoundError as exc:
        raise HTTPException(status_code=404, detail="party not found") from exc


@router.get("/parties/{party_id}", response_model=PublicParty)
def get_party_endpoint(
    party_id: UUID,
    connection: Annotated[Connection, Depends(get_connection)],
) -> PublicParty:
    try:
        return get_public_party(connection, party_id)
    except PartyNotFoundError as exc:
        raise HTTPException(status_code=404, detail="party not found") from exc
