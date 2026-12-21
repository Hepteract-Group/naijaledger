from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.engine import Connection

from naijaledger.api.deps import get_connection
from naijaledger.api.pagination import DEFAULT_LIMIT, LimitQuery, OffsetQuery, page_response
from naijaledger.api.queries import (
    BudgetLineNotFoundError,
    count_public_budget_lines,
    get_public_budget_line,
    get_public_budget_line_provenance,
    list_public_budget_lines,
)
from naijaledger.api.schemas import Page, PublicBudgetLine, PublicBudgetLineProvenance

router = APIRouter(tags=["budget-lines"])


@router.get(
    "/budget-lines",
    response_model=Page[PublicBudgetLine],
    summary="List public budget lines",
    description=(
        "Canonical federal appropriation lines: active, authoritative Act rows. "
        "Amounts are integer kobo. Office is the stored party name. "
        "Each row carries row_class. Parent and TOTAL rows stay readable; "
        "drill-down amounts use row_class=leaf so those headings are not extra money. "
        "Comparison and superseded rows stay readable by id. "
        "`total` is the filtered archive size for pagination."
    ),
)
def list_budget_lines_endpoint(
    connection: Annotated[Connection, Depends(get_connection)],
    limit: LimitQuery = DEFAULT_LIMIT,
    offset: OffsetQuery = 0,
    q: Annotated[
        str | None,
        Query(description="ILIKE filter on code or description"),
    ] = None,
    year: Annotated[int | None, Query(description="Filter by fiscal year")] = None,
    agency_id: Annotated[
        UUID | None,
        Query(description="Filter by office party id"),
    ] = None,
    jurisdiction: Annotated[
        Literal["federal", "state", "lga"] | None,
        Query(description="Filter by jurisdiction"),
    ] = None,
    document: Annotated[
        str | None,
        Query(description="Fetch-path slug of a provenance document", max_length=200),
    ] = None,
    source_id: Annotated[
        UUID | None,
        Query(description="Filter by provenance source id"),
    ] = None,
    row_class: Annotated[
        Literal["leaf", "parent", "total", "unclassified"] | None,
        Query(description="Use leaf so parent and TOTAL rows are not extra money"),
    ] = None,
) -> Page[PublicBudgetLine]:
    items = list_public_budget_lines(
        connection,
        limit=limit,
        offset=offset,
        q=q,
        year=year,
        agency_id=agency_id,
        jurisdiction=jurisdiction,
        document=document,
        source_id=source_id,
        row_class=row_class,
    )
    total = count_public_budget_lines(
        connection,
        q=q,
        year=year,
        agency_id=agency_id,
        jurisdiction=jurisdiction,
        document=document,
        source_id=source_id,
        row_class=row_class,
    )
    return page_response(items, limit=limit, offset=offset, total=total)


@router.get(
    "/budget-lines/{budget_line_id}/provenance",
    response_model=PublicBudgetLineProvenance,
    summary="Provenance edges for one budget line",
    description=(
        "Live document/extraction citation for a budget line. "
        "Zero edges return status=missing (never invent). "
        "No public archive byte download or signed URL in this route."
    ),
)
def get_budget_line_provenance_endpoint(
    budget_line_id: UUID,
    connection: Annotated[Connection, Depends(get_connection)],
) -> PublicBudgetLineProvenance:
    try:
        return get_public_budget_line_provenance(connection, budget_line_id)
    except BudgetLineNotFoundError as exc:
        raise HTTPException(status_code=404, detail="budget line not found") from exc


@router.get("/budget-lines/{budget_line_id}", response_model=PublicBudgetLine)
def get_budget_line_endpoint(
    budget_line_id: UUID,
    connection: Annotated[Connection, Depends(get_connection)],
) -> PublicBudgetLine:
    try:
        return get_public_budget_line(connection, budget_line_id)
    except BudgetLineNotFoundError as exc:
        raise HTTPException(status_code=404, detail="budget line not found") from exc
