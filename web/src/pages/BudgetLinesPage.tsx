import { useEffect, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import {
  fetchBudgetLine,
  fetchBudgetLineProvenance,
  fetchBudgetLines,
  type PublicBudgetLine,
  type PublicBudgetLineProvenance,
} from "../api/budgetLines";
import { isApiFailure } from "../api/client";
import { describeApiLoadError, type ApiLoadErrorCopy } from "../api/failureMessage";
import { fetchPayments } from "../api/payments";
import { ApiErrorBanner } from "../components/ApiErrorBanner";
import { CitedSource } from "../components/CitedSource";
import { DataModeBanner } from "../components/DataModeBanner";
import { PartyNameFilter } from "../components/PartyNameFilter";
import { ProvenanceStrip } from "../components/ProvenanceStrip";
import {
  BUDGET_LINES_PAGE_SIZE,
  documentFilterOptions,
  formatBudgetAmount,
  formatRecordedDay,
  hasBudgetLinesFilters,
  jurisdictionFilterOptions,
  officeNameOrBlank,
  pageRowCopy,
  parseBudgetLinesFilters,
  provenanceByEdge,
  textOrBlank,
  yearFilterOptions,
  yearFilterValue,
} from "../budgetLines/helpers";

type ListState =
  | { kind: "loading" }
  | { kind: "error"; copy: ApiLoadErrorCopy }
  | { kind: "ok"; items: PublicBudgetLine[] };

type DetailState =
  | { kind: "idle" }
  | { kind: "loading" }
  | { kind: "missing" }
  | { kind: "error"; copy: ApiLoadErrorCopy }
  | {
      kind: "ok";
      line: PublicBudgetLine;
      provenance: PublicBudgetLineProvenance | null;
      provenanceFailed: boolean;
      hasOfficePayments: boolean;
    };

function BudgetLineDetailPanel({ detail, listHref }: { detail: DetailState; listHref: string }) {
  if (detail.kind === "idle") {
    return null;
  }
  if (detail.kind === "loading") {
    return <p>Loading budget line…</p>;
  }
  if (detail.kind === "missing") {
    return (
      <section className="detail-panel" aria-label="This budget line">
        <h2 className="detail-panel__title">This budget line</h2>
        <p>This budget line is not in the archive.</p>
        <Link to={listHref}>Back to budget lines</Link>
      </section>
    );
  }
  if (detail.kind === "error") {
    return <ApiErrorBanner copy={detail.copy} />;
  }

  const { line, provenance, provenanceFailed, hasOfficePayments } = detail;
  const edgeSlices = provenance ? provenanceByEdge(provenance) : [];
  const sourceHref = line.source_id ? `/sources/${line.source_id}` : null;

  return (
    <section className="detail-panel" aria-label="This budget line">
      <h2 className="detail-panel__title">This budget line</h2>
      <dl className="detail-panel__dl">
        <div>
          <dt>Year</dt>
          <dd>{line.fiscal_year}</dd>
        </div>
        <div>
          <dt>Office</dt>
          <dd>{officeNameOrBlank(line.agency_name)}</dd>
        </div>
        <div>
          <dt>Code</dt>
          <dd>{textOrBlank(line.code)}</dd>
        </div>
        <div>
          <dt>Description</dt>
          <dd>{textOrBlank(line.description)}</dd>
        </div>
        <div>
          <dt>Allocated</dt>
          <dd>{formatBudgetAmount(line.allocated_amount, line.currency)}</dd>
        </div>
        <div>
          <dt>Revised</dt>
          <dd>{formatBudgetAmount(line.revised_amount, line.currency)}</dd>
        </div>
        <div>
          <dt>Released</dt>
          <dd>{formatBudgetAmount(line.released_amount, line.currency)}</dd>
        </div>
        <div>
          <dt>Utilised</dt>
          <dd>{formatBudgetAmount(line.utilised_amount, line.currency)}</dd>
        </div>
        <div>
          <dt>Currency</dt>
          <dd>{textOrBlank(line.currency)}</dd>
        </div>
        <div>
          <dt>Jurisdiction</dt>
          <dd>{textOrBlank(line.jurisdiction)}</dd>
        </div>
        <div>
          <dt>Region</dt>
          <dd>{textOrBlank(line.region)}</dd>
        </div>
        <div className="detail-panel__quiet">
          <dt>Recorded</dt>
          <dd>{formatRecordedDay(line.created_at)}</dd>
        </div>
        <div className="detail-panel__quiet">
          <dt>Last updated</dt>
          <dd>{formatRecordedDay(line.updated_at)}</dd>
        </div>
        <div className="detail-panel__provenance">
          {provenanceFailed || !provenance || edgeSlices.length === 0 ? (
            <ProvenanceStrip
              provenance={provenance}
              unavailable={provenanceFailed}
              loading={false}
            />
          ) : (
            edgeSlices.map((slice, index) => {
              const edge = slice.edges[0];
              return (
                <div key={edge?.id ?? `edge-${index}`} className="budget-lines-edge">
                  <ProvenanceStrip
                    provenance={slice}
                    unavailable={false}
                    loading={false}
                    heading={index === 0 ? "Provenance" : "Also cited"}
                  />
                  {edge?.page != null ? (
                    <p className="budget-lines-pages">
                      <span className="provenance-strip__chip">page {edge.page}</span>
                    </p>
                  ) : null}
                </div>
              );
            })
          )}
        </div>
      </dl>
      <div className="budget-lines-explore">
        <p>
          <Link to={`/budget-lines?agency_id=${line.agency_id}`}>Other lines for this office</Link>
        </p>
        {hasOfficePayments ? (
          <>
            <p>
              <Link to={`/payments?agency_id=${line.agency_id}`}>
                Payments recorded for this office
              </Link>
            </p>
            <p className="budget-lines-explore__note">
              These payments are recorded for this office. The archive does not show that they were
              paid from this line.
            </p>
          </>
        ) : null}
        {sourceHref && line.source_name ? (
          <p>
            <Link to={sourceHref}>{line.source_name}</Link>
          </p>
        ) : null}
      </div>
      <CitedSource
        citation={{
          id: "budget-lines-sources",
          label: "Source registry",
          href: "/sources",
          kind: "registry",
          note: "Provenance catalog",
        }}
      />
    </section>
  );
}

export function BudgetLinesPage() {
  const { id: budgetLineId } = useParams();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const filters = parseBudgetLinesFilters(params);
  const [list, setList] = useState<ListState>({ kind: "loading" });
  const [detail, setDetail] = useState<DetailState>({ kind: "idle" });

  const listQueryKey = `${filters.q}|${filters.year}|${filters.agencyId}|${filters.jurisdiction}|${filters.document}|${filters.sourceId}|${filters.offset}`;
  const filtersOn = hasBudgetLinesFilters(filters);

  const patchParams = (patch: Record<string, string | null>, resetOffset = false) => {
    const next = new URLSearchParams(params);
    for (const [key, value] of Object.entries(patch)) {
      if (value == null || value === "") {
        next.delete(key);
      } else {
        next.set(key, value);
      }
    }
    if (resetOffset) {
      next.delete("offset");
    }
    setParams(next, { replace: true });
  };

  useEffect(() => {
    let cancelled = false;
    setList({ kind: "loading" });
    void fetchBudgetLines({
      limit: BUDGET_LINES_PAGE_SIZE,
      offset: filters.offset,
      q: filters.q.trim() || undefined,
      year: yearFilterValue(filters.year),
      agency_id: filters.agencyId || undefined,
      jurisdiction: filters.jurisdiction || undefined,
      document: filters.document || undefined,
      source_id: filters.sourceId || undefined,
    })
      .then((page) => {
        if (!cancelled) {
          setList({ kind: "ok", items: page.items });
        }
      })
      .catch((error: unknown) => {
        if (!cancelled) {
          setList({ kind: "error", copy: describeApiLoadError(error) });
        }
      });
    return () => {
      cancelled = true;
    };
  }, [
    listQueryKey,
    filters.offset,
    filters.q,
    filters.year,
    filters.agencyId,
    filters.jurisdiction,
    filters.document,
    filters.sourceId,
  ]);

  useEffect(() => {
    if (!budgetLineId) {
      setDetail({ kind: "idle" });
      return;
    }
    let cancelled = false;
    setDetail({ kind: "loading" });
    void fetchBudgetLine(budgetLineId)
      .then(async (line) => {
        if (cancelled) {
          return;
        }
        const [provenanceResult, paymentsResult] = await Promise.all([
          fetchBudgetLineProvenance(line.id)
            .then((provenance) => ({ ok: true as const, provenance }))
            .catch(() => ({ ok: false as const, provenance: null })),
          fetchPayments({ agency_id: line.agency_id, limit: 1 })
            .then((page) => page.items.length > 0)
            .catch(() => false),
        ]);
        if (cancelled) {
          return;
        }
        setDetail({
          kind: "ok",
          line,
          provenance: provenanceResult.provenance,
          provenanceFailed: !provenanceResult.ok,
          hasOfficePayments: paymentsResult,
        });
      })
      .catch((error: unknown) => {
        if (cancelled) {
          return;
        }
        if (isApiFailure(error) && (error.status === 404 || error.status === 422)) {
          setDetail({ kind: "missing" });
          return;
        }
        setDetail({ kind: "error", copy: describeApiLoadError(error) });
      });
    return () => {
      cancelled = true;
    };
  }, [budgetLineId]);

  const openLine = (id: string) => {
    const search = params.toString();
    navigate(search ? `/budget-lines/${id}?${search}` : `/budget-lines/${id}`);
  };

  const listHref = params.toString() ? `/budget-lines?${params.toString()}` : "/budget-lines";
  const showLive = list.kind === "ok";
  const showEmptyArchive =
    list.kind === "ok" && list.items.length === 0 && !filtersOn && filters.offset === 0;
  const showFilteredEmpty =
    list.kind === "ok" && list.items.length === 0 && filtersOn && filters.offset === 0;
  const canGoNext = list.kind === "ok" && list.items.length === BUDGET_LINES_PAGE_SIZE;
  const canGoPrev = filters.offset > 0;
  const showTable = list.kind === "ok" && list.items.length > 0;
  const showPager = list.kind === "ok" && (list.items.length > 0 || filters.offset > 0);

  return (
    <div className="page page--budget-lines">
      <p className="page__kicker">Budget lines</p>
      <h1 className="page__title">Follow the budget</h1>
      <p className="page__lede">
        What the federation set aside, line by line. See the office, the code, the amount on the
        record, and the archived page it came from. Blank means this archive does not have that fact
        yet.
      </p>

      {showLive ? (
        <DataModeBanner mode="live" message="Budget lines from the public archive." />
      ) : null}

      <div className="explore-controls">
        <label className="explore-field explore-field--grow">
          <span>Code or description contains</span>
          <input
            type="search"
            value={filters.q}
            placeholder="Words from the code or the line"
            onChange={(event) => patchParams({ q: event.target.value || null }, true)}
          />
        </label>
        <label className="explore-field">
          <span>Year</span>
          <select
            value={filters.year}
            onChange={(event) => patchParams({ year: event.target.value || null }, true)}
          >
            {yearFilterOptions().map((option) => (
              <option key={option.value || "all-years"} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </label>
        <PartyNameFilter
          label="Office"
          allLabel="All offices"
          searchPlaceholder="Type an office"
          selectedId={filters.agencyId}
          onSelect={(id) => patchParams({ agency_id: id }, true)}
        />
        <label className="explore-field">
          <span>Jurisdiction</span>
          <select
            value={filters.jurisdiction}
            onChange={(event) => patchParams({ jurisdiction: event.target.value || null }, true)}
          >
            {jurisdictionFilterOptions().map((option) => (
              <option key={option.value || "all-jurisdictions"} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </label>
        <label className="explore-field">
          <span>Document</span>
          <select
            value={filters.document}
            onChange={(event) => patchParams({ document: event.target.value || null }, true)}
          >
            {documentFilterOptions().map((option) => (
              <option key={option.value || "all-documents"} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </label>
      </div>

      {list.kind === "loading" ? <p>Loading budget lines…</p> : null}
      {list.kind === "error" ? <ApiErrorBanner copy={list.copy} /> : null}

      {showEmptyArchive ? (
        <div className="budget-lines-empty">
          <p>No budget lines are in this archive yet.</p>
          <p className="budget-lines-empty__links">
            <Link to="/sources">Meet the sources</Link>
            <Link to="/payments">Follow a payment</Link>
          </p>
        </div>
      ) : null}

      {showFilteredEmpty ? (
        <p className="placeholder">
          No budget lines match these filters. Clear a filter or try fewer words from the code or
          the line.
        </p>
      ) : null}

      {showTable || showPager ? (
        <div className="explore-grid">
          <div className="explore-main">
            {showTable ? (
              <div className="explore-table-wrap">
                <table className="explore-table">
                  <thead>
                    <tr>
                      <th scope="col">Year</th>
                      <th scope="col">Office</th>
                      <th scope="col">Code</th>
                      <th scope="col">Description</th>
                      <th scope="col">Allocated</th>
                      <th scope="col">Source</th>
                    </tr>
                  </thead>
                  <tbody>
                    {list.items.map((row) => (
                      <tr
                        key={row.id}
                        className={budgetLineId === row.id ? "is-active" : undefined}
                        tabIndex={0}
                        onKeyDown={(event) => {
                          if (event.key === "Enter") {
                            openLine(row.id);
                          }
                        }}
                      >
                        <td>{row.fiscal_year}</td>
                        <td>{officeNameOrBlank(row.agency_name)}</td>
                        <td>
                          <button
                            type="button"
                            className="linkish"
                            onClick={() => openLine(row.id)}
                          >
                            {row.code}
                          </button>
                        </td>
                        <td>{textOrBlank(row.description)}</td>
                        <td>{formatBudgetAmount(row.allocated_amount, row.currency)}</td>
                        <td>{textOrBlank(row.source_name)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="placeholder">No budget lines on this page.</p>
            )}
            {showPager ? (
              <div className="budget-lines-pager">
                <button
                  type="button"
                  className="btn btn--ghost"
                  disabled={!canGoPrev}
                  onClick={() => {
                    const previous = Math.max(0, filters.offset - BUDGET_LINES_PAGE_SIZE);
                    patchParams({ offset: previous === 0 ? null : String(previous) });
                  }}
                >
                  Previous
                </button>
                <button
                  type="button"
                  className="btn btn--ghost"
                  disabled={!canGoNext}
                  onClick={() =>
                    patchParams({ offset: String(filters.offset + BUDGET_LINES_PAGE_SIZE) })
                  }
                >
                  Next
                </button>
                <p className="budget-lines-pager__copy">{pageRowCopy(list.items.length)}</p>
              </div>
            ) : null}
          </div>

          <aside className="explore-side">
            <BudgetLineDetailPanel detail={detail} listHref={listHref} />
          </aside>
        </div>
      ) : null}

      {budgetLineId && !showTable && !showPager ? (
        <aside className="explore-side">
          <BudgetLineDetailPanel detail={detail} listHref={listHref} />
        </aside>
      ) : null}
    </div>
  );
}
