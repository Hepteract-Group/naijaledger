from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.engine import Connection

from naijaledger.api.analytics_queries import (
    load_analytics_overview,
    load_analytics_series,
    parse_compare,
    parse_record_type,
    require_known_state,
)
from naijaledger.api.deps import get_connection
from naijaledger.api.schemas import AnalyticsOverview, AnalyticsSeries

router = APIRouter(tags=["analytics"])

RecordTypeQuery = Literal["all", "awards", "budget_lines", "contracts", "payments", "signed_deals"]
CompareQuery = Literal["none", "previous_year", "another_state"]
SeriesMetricQuery = Literal[
    "tender_totals",
    "payments_recorded",
    "federal_allocated",
    "award_count",
]
SeriesGroupQuery = Literal["state", "year", "agency", "supplier", "paid_month"]


@router.get(
    "/analytics/overview",
    response_model=AnalyticsOverview,
    summary="Analytics overview aggregates",
    description=(
        "Bounded national or state overview. Tender totals are stored tender values, "
        "not cash paid. Payments recorded are national and are not state spend. "
        "Budget allocated stays null until the stored federal amounts are checked. "
        "Money in stays null until receipt figures are loaded."
    ),
)
def analytics_overview_endpoint(
    connection: Annotated[Connection, Depends(get_connection)],
    state: Annotated[str | None, Query(min_length=2, max_length=2)] = None,
    year: Annotated[int | None, Query(ge=1900, le=2100)] = None,
    record_type: Annotated[RecordTypeQuery, Query()] = "all",
    compare: Annotated[CompareQuery, Query()] = "none",
    compare_state: Annotated[str | None, Query(min_length=2, max_length=2)] = None,
) -> AnalyticsOverview:
    try:
        state_code = require_known_state(state)
        compare_code = require_known_state(compare_state)
        parsed_record = parse_record_type(record_type)
        parsed_compare = parse_compare(compare)
        return load_analytics_overview(
            connection,
            state=state_code,
            year=year,
            record_type=parsed_record,
            compare=parsed_compare,
            compare_state=compare_code,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="unknown state") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get(
    "/analytics/series",
    response_model=AnalyticsSeries,
    summary="Analytics series aggregates",
    description=(
        "Grouped tender totals or national payments by paid month. "
        "Does not return payment or budget-line tables. "
        "Federal allocated series stay empty until the stored federal amounts are checked."
    ),
)
def analytics_series_endpoint(
    connection: Annotated[Connection, Depends(get_connection)],
    metric: Annotated[SeriesMetricQuery, Query()],
    group_by: Annotated[SeriesGroupQuery, Query()],
    state: Annotated[str | None, Query(min_length=2, max_length=2)] = None,
    year: Annotated[int | None, Query(ge=1900, le=2100)] = None,
    record_type: Annotated[RecordTypeQuery, Query()] = "all",
) -> AnalyticsSeries:
    try:
        state_code = require_known_state(state)
        parsed_record = parse_record_type(record_type)
        return load_analytics_series(
            connection,
            metric=metric,
            group_by=group_by,
            state=state_code,
            year=year,
            record_type=parsed_record,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="unknown state") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
