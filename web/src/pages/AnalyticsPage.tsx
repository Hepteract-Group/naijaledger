import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import {
  fetchAnalyticsOverview,
  fetchAnalyticsSeries,
  type AnalyticsOverview,
  type AnalyticsSeries,
} from "../api/analytics";
import { isApiFailure } from "../api/client";
import { fetchFacets, type FacetState } from "../api/facets";
import { describeApiLoadError, type ApiLoadErrorCopy } from "../api/failureMessage";
import {
  BLANK,
  COMPARE_OPTIONS,
  RECORD_TYPE_OPTIONS,
  VIEW_OPTIONS,
  compareIsReady,
  formatAnalyticsAmount,
  honestyReason,
  parseAnalyticsFilters,
  sortedStateOptions,
  type AnalyticsFilters,
  type AnalyticsView,
} from "../analytics/helpers";
import { ApiErrorBanner } from "../components/ApiErrorBanner";

type LoadState =
  | { kind: "loading" }
  | { kind: "error"; copy: ApiLoadErrorCopy }
  | {
      kind: "ok";
      overview: AnalyticsOverview;
      tenderSeries: AnalyticsSeries;
      paymentSeries: AnalyticsSeries;
    };

function skippedSeries(
  metric: AnalyticsSeries["metric"],
  groupBy: AnalyticsSeries["group_by"],
  caption: string,
): AnalyticsSeries {
  return {
    metric,
    group_by: groupBy,
    points: [],
    n: 0,
    blank_count: 0,
    truncated: false,
    caption,
    unavailable_reason: null,
  };
}

function patchFilters(
  current: URLSearchParams,
  patch: Partial<Record<string, string>>,
): URLSearchParams {
  const next = new URLSearchParams(current);
  for (const [key, value] of Object.entries(patch)) {
    if (!value || value === "all" || value === "none" || (key === "view" && value === "overview")) {
      next.delete(key);
    } else {
      next.set(key, value);
    }
  }
  return next;
}

function TotalCard({ label, value, caption }: { label: string; value: string; caption: string }) {
  return (
    <div className={`analytics-kpi${value === BLANK ? " analytics-kpi--blank" : ""}`}>
      <span>{label}</span>
      <strong>{value}</strong>
      <em>{caption}</em>
    </div>
  );
}

function rankingHref(state: string, year: string): string {
  const params = new URLSearchParams({ resource: "tenders", state });
  if (year) {
    params.set("year", year);
  }
  return `/explore?${params.toString()}`;
}

function RankChart({ series, year }: { series: AnalyticsSeries; year: string }) {
  const max = Math.max(0, ...series.points.map((point) => point.value ?? 0));
  return (
    <ol className="analytics-bars">
      {series.points.map((point) => {
        const width = max > 0 && point.value != null ? Math.round((point.value / max) * 100) : 0;
        return (
          <li key={point.key}>
            <Link to={rankingHref(point.key, year)}>{point.label}</Link>
            <div className="analytics-bars__track" aria-hidden>
              <div className="analytics-bars__fill" style={{ width: `${width}%` }} />
            </div>
            <span>
              {point.value == null ? BLANK : formatAnalyticsAmount(point.value)}
              {point.value == null ? ` · ${point.n} tenders` : ""}
            </span>
          </li>
        );
      })}
    </ol>
  );
}

function MonthChart({ series }: { series: AnalyticsSeries }) {
  const max = Math.max(0, ...series.points.map((point) => point.value ?? 0));
  return (
    <ol className="analytics-months">
      {series.points.map((point) => {
        const height = max > 0 && point.value != null ? Math.round((point.value / max) * 100) : 0;
        return (
          <li key={point.key}>
            <div className="analytics-months__col" style={{ height: `${Math.max(height, 4)}%` }} />
            <span>{point.label}</span>
            <strong>{formatAnalyticsAmount(point.value)}</strong>
          </li>
        );
      })}
    </ol>
  );
}

function PendingView({ view }: { view: AnalyticsView }) {
  if (view === "map") {
    return (
      <section className="analytics-pending">
        <h2>Map</h2>
        <p>
          The labelled Map view is not on this page yet. The current Map page still shows tender
          totals by state.
        </p>
        <p>
          <Link to="/map">Open Map</Link>
        </p>
      </section>
    );
  }
  if (view === "connections") {
    return (
      <section className="analytics-pending">
        <h2>Connections</h2>
        <p>
          Connections will draw stored procurement links from left to right. That view is not on
          this page yet. Graph still shows the current archive links.
        </p>
        <p>
          <Link to="/graph">Open Graph</Link>
        </p>
      </section>
    );
  }
  return (
    <section className="analytics-pending">
      <h2>Build a chart</h2>
      <p>The chart builder is not on this page yet. Overview charts stay here.</p>
    </section>
  );
}

export function AnalyticsPage() {
  const [params, setParams] = useSearchParams();
  const filters = parseAnalyticsFilters(params);
  const [states, setStates] = useState<FacetState[]>([]);
  const [years, setYears] = useState<number[]>([]);
  const [load, setLoad] = useState<LoadState>({ kind: "loading" });

  const yearNumber = filters.year ? Number(filters.year) : undefined;
  const readyCompare = compareIsReady(filters);

  useEffect(() => {
    let cancelled = false;
    void fetchFacets()
      .then((data) => {
        if (!cancelled) {
          setStates(sortedStateOptions(data.states));
          setYears([...data.years].sort((left, right) => right - left));
        }
      })
      .catch(() => {
        if (!cancelled) {
          setStates([]);
          setYears([]);
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (filters.view !== "overview") {
      return;
    }
    let cancelled = false;
    setLoad({ kind: "loading" });
    const overviewParams = {
      state: filters.state || undefined,
      year: Number.isInteger(yearNumber) ? yearNumber : undefined,
      record_type: filters.recordType,
      compare: readyCompare ? filters.compare : "none",
      compare_state:
        readyCompare && filters.compare === "another_state" ? filters.compareState : undefined,
    };
    const showTenders = filters.recordType === "all" || filters.recordType === "contracts";
    const showPayments = filters.recordType === "all" || filters.recordType === "payments";
    const seriesState = filters.state || undefined;
    const seriesYear = Number.isInteger(yearNumber) ? yearNumber : undefined;
    void Promise.all([
      fetchAnalyticsOverview(overviewParams),
      showTenders
        ? fetchAnalyticsSeries({
            metric: "tender_totals",
            group_by: "state",
            state: seriesState,
            year: seriesYear,
            record_type: filters.recordType,
          })
        : Promise.resolve(skippedSeries("tender_totals", "state", "Tender totals")),
      showPayments
        ? fetchAnalyticsSeries({
            metric: "payments_recorded",
            group_by: "paid_month",
            state: seriesState,
            year: seriesYear,
            record_type: filters.recordType,
          })
        : Promise.resolve(skippedSeries("payments_recorded", "paid_month", "Payments recorded")),
    ])
      .then(([overview, tenderSeries, paymentSeries]) => {
        if (!cancelled) {
          setLoad({ kind: "ok", overview, tenderSeries, paymentSeries });
        }
      })
      .catch((error: unknown) => {
        if (!cancelled) {
          const copy =
            isApiFailure(error) && error.status === 404
              ? { summary: "That state is not in the archive.", showEngineHint: false }
              : describeApiLoadError(error);
          setLoad({ kind: "error", copy });
        }
      });
    return () => {
      cancelled = true;
    };
  }, [
    filters.compare,
    filters.compareState,
    filters.recordType,
    filters.state,
    filters.view,
    filters.year,
    readyCompare,
    yearNumber,
  ]);

  const stateOptions = useMemo(() => sortedStateOptions(states), [states]);

  const onFilter = (patch: Partial<Record<string, string>>) => {
    setParams(patchFilters(params, patch), { replace: true });
  };

  return (
    <div className="page page--analytics">
      <h1 className="page__title">Follow the public money</h1>
      <p className="page__lede">
        See recorded tender totals and payments side by side. A payment is a recorded transfer. It
        is not proof that a budget line funded that payment, unless a source says so.
      </p>
      <p className="analytics-note">
        Blank means the archive does not have the figure. Tender totals are recorded process value,
        not cash paid.
      </p>

      <div className="analytics-controls">
        <label className="explore-field">
          <span>View</span>
          <select
            aria-label="View"
            value={filters.view}
            onChange={(event) => onFilter({ view: event.target.value })}
          >
            {VIEW_OPTIONS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </label>
        <label className="explore-field">
          <span>State</span>
          <select
            aria-label="State"
            value={filters.state}
            onChange={(event) => onFilter({ state: event.target.value, compare_state: "" })}
          >
            <option value="">All states</option>
            {stateOptions.map((state) => (
              <option key={state.code} value={state.code}>
                {state.name}
              </option>
            ))}
          </select>
        </label>
        <label className="explore-field">
          <span>Year</span>
          <select
            aria-label="Year"
            value={filters.year}
            onChange={(event) => onFilter({ year: event.target.value })}
          >
            <option value="">All years</option>
            {years.map((year) => (
              <option key={year} value={String(year)}>
                {year}
              </option>
            ))}
          </select>
        </label>
        <label className="explore-field">
          <span>Record type</span>
          <select
            aria-label="Record type"
            value={filters.recordType}
            onChange={(event) => onFilter({ record_type: event.target.value })}
          >
            {RECORD_TYPE_OPTIONS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </label>
        <label className="explore-field">
          <span>Compare</span>
          <select
            aria-label="Compare"
            value={filters.compare}
            onChange={(event) => onFilter({ compare: event.target.value })}
          >
            {COMPARE_OPTIONS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </label>
        {filters.compare === "another_state" ? (
          <label className="explore-field">
            <span>Compare state</span>
            <select
              aria-label="Compare state"
              value={filters.compareState}
              onChange={(event) => onFilter({ compare_state: event.target.value })}
            >
              <option value="">Choose a state</option>
              {stateOptions.map((state) => (
                <option key={state.code} value={state.code}>
                  {state.name}
                </option>
              ))}
            </select>
          </label>
        ) : null}
      </div>

      {filters.view !== "overview" ? <PendingView view={filters.view} /> : null}

      {filters.view === "overview" && load.kind === "loading" ? (
        <p role="status">Loading the archive totals…</p>
      ) : null}
      {filters.view === "overview" && load.kind === "error" ? (
        <ApiErrorBanner copy={load.copy} />
      ) : null}
      {filters.view === "overview" && load.kind === "ok" ? (
        <OverviewBody filters={filters} load={load} readyCompare={readyCompare} />
      ) : null}
    </div>
  );
}

function compareSideLabel(filters: AnalyticsFilters, side: "current" | "compare"): string {
  if (filters.compare === "previous_year" && filters.year) {
    const year = Number(filters.year);
    return side === "current" ? String(year) : String(year - 1);
  }
  if (filters.compare === "another_state") {
    return side === "current" ? filters.state : filters.compareState;
  }
  return side === "current" ? "This filter" : "Compare";
}

function OverviewTotals({
  overview,
  filters,
}: {
  overview: AnalyticsOverview;
  filters: AnalyticsFilters;
}) {
  const showTenders = filters.recordType === "all" || filters.recordType === "contracts";
  const showPayments = filters.recordType === "all" || filters.recordType === "payments";
  const showAwards = filters.recordType === "awards";
  const showSigned = filters.recordType === "signed_deals";
  const federalCaption =
    honestyReason(overview.honesty, "federal_allocated") ??
    "The stored federal amounts are being checked.";
  const moneyInCaption =
    honestyReason(overview.honesty, "money_in") ?? "FAAC and other receipt figures are not loaded.";
  const paymentsBlank = overview.payments_recorded_kobo == null;

  return (
    <>
      <div className="analytics-kpis">
        <TotalCard label="Money in" value={BLANK} caption={moneyInCaption} />
        <TotalCard
          label="Budget allocated"
          value={BLANK}
          caption={`${federalCaption} Source family: federal budget lines.`}
        />
        {showTenders ? (
          <TotalCard
            label="Tender totals"
            value={formatAnalyticsAmount(overview.tender_totals_kobo)}
            caption={`Sum of stored tender values. Recorded process value, not cash paid. ${overview.tender_count} tenders. ${overview.tender_blank_amount_count} have no amount. Source family: tender records.`}
          />
        ) : (
          <TotalCard
            label="Tender totals"
            value={BLANK}
            caption={
              honestyReason(overview.honesty, "tender_totals") ??
              "This record type does not report tender totals."
            }
          />
        )}
        {showPayments ? (
          <TotalCard
            label="Payments recorded"
            value={paymentsBlank ? BLANK : formatAnalyticsAmount(overview.payments_recorded_kobo)}
            caption={
              paymentsBlank
                ? (overview.payments_recorded_unavailable_reason ??
                  honestyReason(overview.honesty, "payments_recorded") ??
                  "No stored payment amount for this filter.")
                : "Sum of BudgIT GovSpend payments. Not linked to contracts. Not a state spend figure. Source family: BudgIT GovSpend payments."
            }
          />
        ) : (
          <TotalCard
            label="Payments recorded"
            value={BLANK}
            caption={
              honestyReason(overview.honesty, "payments_recorded") ??
              "This record type does not report payments recorded."
            }
          />
        )}
      </div>

      {showAwards ? (
        <p className="analytics-note">
          Awards: {overview.award_count == null ? BLANK : overview.award_count}. Award count is not
          a money total.
        </p>
      ) : null}
      {showSigned ? (
        <p className="analytics-note">
          Signed deals: {BLANK}.{" "}
          {overview.signed_deal_unavailable_reason ?? "no public signed-deal list"}.
        </p>
      ) : null}
    </>
  );
}

function OverviewBody({
  filters,
  load,
  readyCompare,
}: {
  filters: AnalyticsFilters;
  load: Extract<LoadState, { kind: "ok" }>;
  readyCompare: boolean;
}) {
  const { overview, tenderSeries, paymentSeries } = load;
  const showTenders = filters.recordType === "all" || filters.recordType === "contracts";
  const showPayments = filters.recordType === "all" || filters.recordType === "payments";

  return (
    <>
      {filters.compare === "previous_year" && !filters.year ? (
        <p className="analytics-note">Previous year needs a chosen year.</p>
      ) : null}
      {filters.compare === "another_state" && !readyCompare ? (
        <p className="analytics-note">Another state needs a chosen state and a second state.</p>
      ) : null}

      {overview.compare_overview ? (
        <div className="analytics-compare">
          <section>
            <h2>{compareSideLabel(filters, "current")}</h2>
            <OverviewTotals overview={overview} filters={filters} />
          </section>
          <section>
            <h2>{compareSideLabel(filters, "compare")}</h2>
            <OverviewTotals overview={overview.compare_overview} filters={filters} />
          </section>
        </div>
      ) : (
        <OverviewTotals overview={overview} filters={filters} />
      )}

      {showTenders ? (
        <section className="analytics-card">
          <h2>States by tender totals</h2>
          {tenderSeries.points.length === 0 ? (
            <p>{tenderSeries.unavailable_reason ?? "No stored tender totals for this filter."}</p>
          ) : (
            <RankChart series={tenderSeries} year={filters.year} />
          )}
          <p className="analytics-reading">
            How to read this: each bar is the sum of stored tender values in that state. This is not
            cash paid. A state with tenders and no stored amount stays blank. These bars follow the
            selected state and year. Open a state to list its tenders. Source family: tender
            records.
          </p>
        </section>
      ) : null}

      {showPayments ? (
        <section className="analytics-card">
          <h2>Payments recorded by paid month</h2>
          {paymentSeries.unavailable_reason ? (
            <p>{paymentSeries.unavailable_reason}</p>
          ) : paymentSeries.points.length === 0 ? (
            <p>No stored paid-month rows for this filter.</p>
          ) : (
            <MonthChart series={paymentSeries} />
          )}
          <p className="analytics-reading">
            How to read this: each bar is the sum of recorded payment amounts in that paid month,
            national only. A blank month or empty chart means the archive has no stored paid-month
            amount for this filter. This is not state spend, and it does not show that a budget
            funded a payment. These bars follow the selected year. Source family: BudgIT GovSpend
            payments.
          </p>
        </section>
      ) : null}
    </>
  );
}
