"""Bounded Analytics aggregates (spec 0063). Never ships full payment or budget tables."""

from __future__ import annotations

from typing import Any, Literal, TypeGuard

from sqlalchemy import text
from sqlalchemy.engine import Connection

from naijaledger.api.schemas import (
    AnalyticsHonesty,
    AnalyticsOverview,
    AnalyticsSeries,
    AnalyticsSeriesPoint,
)
from naijaledger.finance.geo import normalize_state_code, state_name_for_code

RecordType = Literal["all", "awards", "budget_lines", "contracts", "payments", "signed_deals"]
CompareMode = Literal["none", "previous_year", "another_state"]
SeriesMetric = Literal["tender_totals", "payments_recorded", "federal_allocated", "award_count"]
SeriesGroup = Literal["state", "year", "agency", "supplier", "paid_month"]

RECORD_TYPES: tuple[RecordType, ...] = (
    "all",
    "awards",
    "budget_lines",
    "contracts",
    "payments",
    "signed_deals",
)
COMPARE_MODES: tuple[CompareMode, ...] = ("none", "previous_year", "another_state")
SERIES_METRICS: tuple[SeriesMetric, ...] = (
    "tender_totals",
    "payments_recorded",
    "federal_allocated",
    "award_count",
)
SERIES_GROUPS: tuple[SeriesGroup, ...] = ("state", "year", "agency", "supplier", "paid_month")

MONEY_IN_REASON = "FAAC and other receipt figures are not loaded."
FEDERAL_CHECKING_REASON = "The stored federal amounts are being checked."
FEDERAL_STATE_REASON = (
    "Loaded budget lines are federal. The stored federal amounts are being checked."
)
PAYMENTS_NO_STATE_REASON = "Payments have no state."
SIGNED_DEAL_REASON = "no public signed-deal list"
SERIES_CAP = 200

TENDER_FAMILY = "tender records"
AWARD_FAMILY = "award records"
PAYMENT_FAMILY = "BudgIT GovSpend payments"
BUDGET_FAMILY = "federal budget lines"


def _is_record_type(value: str) -> TypeGuard[RecordType]:
    return value in RECORD_TYPES


def _is_compare(value: str) -> TypeGuard[CompareMode]:
    return value in COMPARE_MODES


def parse_record_type(raw: str | None) -> RecordType:
    value = (raw or "all").strip() or "all"
    if not _is_record_type(value):
        raise ValueError("unknown record_type")
    return value


def parse_compare(raw: str | None) -> CompareMode:
    value = (raw or "none").strip() or "none"
    if not _is_compare(value):
        raise ValueError("unknown compare")
    return value


def require_known_state(raw: str | None) -> str | None:
    if raw is None or not raw.strip():
        return None
    code = normalize_state_code(raw)
    if code is None:
        raise KeyError("unknown state")
    return code


def _tender_filters(state: str | None, year: int | None) -> tuple[str, dict[str, Any]]:
    clauses = ["TRUE"]
    params: dict[str, Any] = {}
    if state is not None:
        clauses.append("state_code = :state")
        params["state"] = state
    if year is not None:
        clauses.append("fiscal_year = :year")
        params["year"] = year
    return " AND ".join(clauses), params


def _payment_year_clause(year: int | None) -> tuple[str, dict[str, Any]]:
    if year is None:
        return "TRUE", {}
    return "paid_at IS NOT NULL AND EXTRACT(YEAR FROM paid_at) = :year", {"year": year}


def _award_filters(state: str | None, year: int | None) -> tuple[str, dict[str, Any]]:
    clauses = ["TRUE"]
    params: dict[str, Any] = {}
    if state is not None:
        clauses.append("t.state_code = :state")
        params["state"] = state
    if year is not None:
        clauses.append("a.awarded_at IS NOT NULL AND EXTRACT(YEAR FROM a.awarded_at) = :year")
        params["year"] = year
    return " AND ".join(clauses), params


def _count_blank_tender_years(connection: Connection, state: str | None) -> int:
    clause = "fiscal_year IS NULL"
    params: dict[str, Any] = {}
    if state is not None:
        clause += " AND state_code = :state"
        params["state"] = state
    row = connection.execute(
        text(f"SELECT COUNT(*) AS n FROM tenders WHERE {clause}"),
        params,
    ).one()
    return int(row.n)


def _count_blank_payment_years(connection: Connection) -> int:
    row = connection.execute(text("SELECT COUNT(*) AS n FROM payments WHERE paid_at IS NULL")).one()
    return int(row.n)


def _count_blank_award_years(connection: Connection, state: str | None) -> int:
    clause = "a.awarded_at IS NULL"
    params: dict[str, Any] = {}
    join = "LEFT JOIN tenders t ON t.id = a.tender_id"
    if state is not None:
        clause += " AND t.state_code = :state"
        params["state"] = state
    row = connection.execute(
        text(f"SELECT COUNT(*) AS n FROM awards a {join} WHERE {clause}"),
        params,
    ).one()
    return int(row.n)


def _count_blank_award_states(connection: Connection) -> int:
    row = connection.execute(
        text(
            """
            SELECT COUNT(*) AS n
            FROM awards a
            LEFT JOIN tenders t ON t.id = a.tender_id
            WHERE t.state_code IS NULL
            """
        )
    ).one()
    return int(row.n)


def _canonical_federal_budget_sql() -> str:
    return (
        "jurisdiction = 'federal'"
        " AND COALESCE(meta->>'status', '') = 'active'"
        " AND COALESCE(meta->>'document_role', '') = 'authoritative'"
    )


def _federal_counts(connection: Connection, year: int | None) -> tuple[int, int]:
    clauses = [_canonical_federal_budget_sql()]
    params: dict[str, Any] = {}
    if year is not None:
        clauses.append("fiscal_year = :year")
        params["year"] = year
    where_sql = " AND ".join(clauses)
    row = connection.execute(
        text(
            f"""
            SELECT
              COUNT(*) FILTER (WHERE allocated_amount IS NULL) AS blank_count,
              COUNT(*) FILTER (
                WHERE description IS NOT NULL AND description ILIKE '%TOTAL%'
              ) AS total_like_count
            FROM budget_lines
            WHERE {where_sql}
            """
        ),
        params,
    ).one()
    return int(row.blank_count), int(row.total_like_count)


def _count_blank_federal_years(connection: Connection) -> int:
    row = connection.execute(
        text(
            """
            SELECT COUNT(*) AS n
            FROM budget_lines
            WHERE jurisdiction = 'federal'
              AND fiscal_year IS NULL
              AND COALESCE(meta->>'status', '') = 'active'
              AND COALESCE(meta->>'document_role', '') = 'authoritative'
            """
        )
    ).one()
    return int(row.n)


def _tender_totals(
    connection: Connection,
    *,
    state: str | None,
    year: int | None,
) -> tuple[int | None, int, int]:
    where_sql, params = _tender_filters(state, year)
    row = connection.execute(
        text(
            f"""
            SELECT
              SUM(value_amount) AS total,
              COUNT(*) AS n,
              COUNT(*) FILTER (WHERE value_amount IS NULL) AS blank_amount
            FROM tenders
            WHERE {where_sql}
            """
        ),
        params,
    ).one()
    count = int(row.n)
    if count == 0:
        return None, 0, 0
    total = int(row.total) if row.total is not None else None
    if total == 0:
        total = None
    return total, count, int(row.blank_amount)


def _payments_recorded(
    connection: Connection,
    *,
    year: int | None,
) -> tuple[int | None, int]:
    where_sql, params = _payment_year_clause(year)
    row = connection.execute(
        text(
            f"""
            SELECT SUM(amount) AS total, COUNT(*) AS n
            FROM payments
            WHERE {where_sql}
            """
        ),
        params,
    ).one()
    count = int(row.n)
    if count == 0:
        return None, 0
    return int(row.total) if row.total is not None else None, count


def _award_count(
    connection: Connection,
    *,
    state: str | None,
    year: int | None,
) -> int | None:
    where_sql, params = _award_filters(state, year)
    row = connection.execute(
        text(
            f"""
            SELECT COUNT(*) AS n
            FROM awards a
            LEFT JOIN tenders t ON t.id = a.tender_id
            WHERE {where_sql}
            """
        ),
        params,
    ).one()
    count = int(row.n)
    return count if count > 0 else None


def _honesty(
    *,
    record_type: RecordType,
    state: str | None,
    tender_totals: int | None,
    payments_recorded: int | None,
    payments_reason: str | None,
    award_count: int | None,
) -> list[AnalyticsHonesty]:
    federal_reason = FEDERAL_STATE_REASON if state is not None else FEDERAL_CHECKING_REASON
    rows = [
        AnalyticsHonesty(
            metric="money_in",
            caption="Money in",
            unavailable_reason=MONEY_IN_REASON,
        ),
        AnalyticsHonesty(
            metric="federal_allocated",
            caption="Budget allocated",
            unavailable_reason=federal_reason,
        ),
    ]
    tender_reason = None
    if record_type not in {"all", "contracts"}:
        tender_reason = "This record type does not report tender totals."
        tender_totals = None
    elif tender_totals is None:
        tender_reason = "No stored tender amount for this filter."
    rows.append(
        AnalyticsHonesty(
            metric="tender_totals",
            caption="Tender totals",
            unavailable_reason=tender_reason,
        )
    )
    payment_reason = payments_reason
    if record_type not in {"all", "payments"}:
        payment_reason = "This record type does not report payments recorded."
    elif payments_recorded is None and payment_reason is None:
        payment_reason = "No stored payment amount for this filter."
    rows.append(
        AnalyticsHonesty(
            metric="payments_recorded",
            caption="Payments recorded",
            unavailable_reason=payment_reason,
        )
    )
    if record_type == "awards":
        rows.append(
            AnalyticsHonesty(
                metric="award_count",
                caption="Awards",
                unavailable_reason=(
                    None if award_count is not None else "No stored awards for this filter."
                ),
            )
        )
    if record_type == "signed_deals":
        rows.append(
            AnalyticsHonesty(
                metric="signed_deal_count",
                caption="Signed deals",
                unavailable_reason=SIGNED_DEAL_REASON,
            )
        )
    return rows


def _source_families(record_type: RecordType, state: str | None) -> list[str]:
    families: list[str] = []
    if record_type in {"all", "contracts"}:
        families.append(TENDER_FAMILY)
    if record_type in {"all", "awards"}:
        families.append(AWARD_FAMILY)
    if record_type in {"all", "payments"} and state is None:
        families.append(PAYMENT_FAMILY)
    if record_type in {"all", "budget_lines"}:
        families.append(BUDGET_FAMILY)
    return families


def load_analytics_overview(
    connection: Connection,
    *,
    state: str | None = None,
    year: int | None = None,
    record_type: RecordType = "all",
    compare: CompareMode = "none",
    compare_state: str | None = None,
) -> AnalyticsOverview:
    tender_totals, tender_count, tender_blank_amount = _tender_totals(
        connection, state=state, year=year
    )
    if record_type not in {"all", "contracts"}:
        tender_totals = None
        if record_type != "all":
            tender_count = 0
            tender_blank_amount = 0

    payments_reason: str | None = None
    payments_recorded: int | None = None
    if state is not None:
        payments_reason = PAYMENTS_NO_STATE_REASON
    elif record_type not in {"all", "payments"}:
        payments_reason = "This record type does not report payments recorded."
    else:
        payments_recorded, _payment_n = _payments_recorded(connection, year=year)
        if payments_recorded is None:
            payments_reason = "No stored payment amount for this filter."

    award_count: int | None = None
    if record_type in {"all", "awards"}:
        award_count = _award_count(connection, state=state, year=year)
    elif record_type != "all":
        award_count = None

    blank_alloc, total_like = _federal_counts(connection, year)
    overview = AnalyticsOverview(
        money_in_kobo=None,
        federal_allocated_sum_kobo=None,
        federal_allocated_blank_count=blank_alloc,
        federal_total_like_description_count=total_like,
        tender_totals_kobo=tender_totals,
        tender_count=tender_count if record_type in {"all", "contracts"} else 0,
        tender_blank_amount_count=tender_blank_amount if record_type in {"all", "contracts"} else 0,
        payments_recorded_kobo=payments_recorded,
        payments_recorded_unavailable_reason=payments_reason,
        award_count=award_count,
        award_blank_year_count=_count_blank_award_years(connection, state),
        award_blank_state_count=_count_blank_award_states(connection),
        signed_deal_count=None,
        signed_deal_unavailable_reason=SIGNED_DEAL_REASON,
        signed_deal_blank_year_count=0,
        signed_deal_blank_state_count=0,
        tender_blank_year_count=_count_blank_tender_years(connection, state),
        payments_blank_year_count=_count_blank_payment_years(connection),
        federal_allocated_blank_year_count=_count_blank_federal_years(connection),
        source_families=_source_families(record_type, state),
        compare=compare,
        compare_overview=None,
        honesty=_honesty(
            record_type=record_type,
            state=state,
            tender_totals=tender_totals,
            payments_recorded=payments_recorded,
            payments_reason=payments_reason,
            award_count=award_count,
        ),
    )
    if compare == "none":
        return overview
    if compare == "previous_year":
        if year is None:
            raise ValueError("compare=previous_year requires year")
        nested = load_analytics_overview(
            connection,
            state=state,
            year=year - 1,
            record_type=record_type,
            compare="none",
        )
        return overview.model_copy(update={"compare_overview": nested})
    if state is None or compare_state is None:
        raise ValueError("compare=another_state requires state and compare_state")
    nested = load_analytics_overview(
        connection,
        state=compare_state,
        year=year,
        record_type=record_type,
        compare="none",
    )
    return overview.model_copy(update={"compare_overview": nested})


def _series_cap(points: list[AnalyticsSeriesPoint]) -> tuple[list[AnalyticsSeriesPoint], bool]:
    if len(points) <= SERIES_CAP:
        return points, False
    return points[:SERIES_CAP], True


def load_analytics_series(
    connection: Connection,
    *,
    metric: SeriesMetric,
    group_by: SeriesGroup,
    state: str | None = None,
    year: int | None = None,
    record_type: RecordType = "all",
) -> AnalyticsSeries:
    if metric == "federal_allocated":
        return AnalyticsSeries(
            metric=metric,
            group_by=group_by,
            points=[],
            n=0,
            blank_count=0,
            truncated=False,
            caption="Budget allocated",
            unavailable_reason=(
                FEDERAL_STATE_REASON if state is not None else FEDERAL_CHECKING_REASON
            ),
        )
    if metric == "tender_totals" and group_by == "state":
        if record_type not in {"all", "contracts"}:
            return AnalyticsSeries(
                metric=metric,
                group_by=group_by,
                points=[],
                n=0,
                blank_count=0,
                truncated=False,
                caption="Tender totals",
                unavailable_reason="This record type does not report tender totals.",
            )
        where_sql, params = _tender_filters(state, year)
        rows = connection.execute(
            text(
                f"""
                SELECT state_code,
                       SUM(value_amount) AS total,
                       COUNT(*) AS n
                FROM tenders
                WHERE state_code IS NOT NULL AND {where_sql}
                GROUP BY state_code
                """
            ),
            params,
        ).all()
        points: list[AnalyticsSeriesPoint] = []
        blank_count = 0
        total_n = 0
        for row in rows:
            code = str(row.state_code)
            n = int(row.n)
            total_n += n
            raw_total = int(row.total) if row.total is not None else None
            value = None if raw_total is None or raw_total == 0 else raw_total
            if value is None:
                blank_count += 1
            points.append(
                AnalyticsSeriesPoint(
                    key=code,
                    label=state_name_for_code(code) or code,
                    value=value,
                    n=n,
                )
            )
        points.sort(key=lambda point: (-(point.value or -1), point.label.casefold()))
        capped, truncated = _series_cap(points)
        return AnalyticsSeries(
            metric=metric,
            group_by=group_by,
            points=capped,
            n=total_n,
            blank_count=blank_count,
            truncated=truncated,
            caption="Tender totals",
        )
    if metric == "payments_recorded" and group_by == "paid_month":
        if state is not None:
            return AnalyticsSeries(
                metric=metric,
                group_by=group_by,
                points=[],
                n=0,
                blank_count=0,
                truncated=False,
                caption="Payments recorded",
                unavailable_reason=PAYMENTS_NO_STATE_REASON,
            )
        if record_type not in {"all", "payments"}:
            return AnalyticsSeries(
                metric=metric,
                group_by=group_by,
                points=[],
                n=0,
                blank_count=0,
                truncated=False,
                caption="Payments recorded",
                unavailable_reason="This record type does not report payments recorded.",
            )
        where_sql, params = _payment_year_clause(year)
        blank_row = connection.execute(
            text("SELECT COUNT(*) AS n FROM payments WHERE paid_at IS NULL")
        ).one()
        rows = connection.execute(
            text(
                f"""
                SELECT to_char(paid_at, 'YYYY-MM') AS month_key,
                       SUM(amount) AS total,
                       COUNT(*) AS n
                FROM payments
                WHERE paid_at IS NOT NULL AND {where_sql}
                GROUP BY 1
                ORDER BY 1
                """
            ),
            params,
        ).all()
        points = [
            AnalyticsSeriesPoint(
                key=str(row.month_key),
                label=str(row.month_key),
                value=int(row.total) if row.total is not None else None,
                n=int(row.n),
            )
            for row in rows
        ]
        capped, truncated = _series_cap(points)
        return AnalyticsSeries(
            metric=metric,
            group_by=group_by,
            points=capped,
            n=sum(point.n for point in points),
            blank_count=int(blank_row.n),
            truncated=truncated,
            caption="Payments recorded",
        )
    raise ValueError("unsupported series")
