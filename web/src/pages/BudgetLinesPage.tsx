import { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { fetchBudgetLines, type PublicBudgetLine } from "../api/budgetLines";
import { describeApiLoadError, type ApiLoadErrorCopy } from "../api/failureMessage";
import { ApiErrorBanner } from "../components/ApiErrorBanner";
import { DataModeBanner } from "../components/DataModeBanner";
import { PartyNameFilter } from "../components/PartyNameFilter";
import {
  BUDGET_LINES_PAGE_SIZE,
  documentFilterOptions,
  formatBudgetLineAmount,
  hasBudgetLinesFilters,
  jurisdictionFilterOptions,
  officeNameOrBlank,
  pageRowCopy,
  parseBudgetLinesFilters,
  textOrBlank,
  yearFilterOptions,
  yearFilterValue,
} from "../budgetLines/helpers";
import { parseRowId } from "../record/listQuery";
import { openRecordFromList } from "../record/openRecord";
import { useListRowRestore } from "../record/useListRowRestore";

type ListState =
  | { kind: "loading" }
  | { kind: "error"; copy: ApiLoadErrorCopy }
  | { kind: "ok"; items: PublicBudgetLine[] };

export function BudgetLinesPage() {
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const filters = parseBudgetLinesFilters(params);
  const restoreRow = parseRowId(params.get("row"));
  const [list, setList] = useState<ListState>({ kind: "loading" });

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

  useListRowRestore(restoreRow, list.kind === "ok");

  const openLine = (id: string) => {
    openRecordFromList(navigate, "/budget-lines", `/budget-lines/${id}`, params.toString(), id);
  };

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
                      data-record-row={row.id}
                      className={restoreRow === row.id ? "is-active" : undefined}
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
                        <button type="button" className="linkish" onClick={() => openLine(row.id)}>
                          {row.code}
                        </button>
                      </td>
                      <td>{textOrBlank(row.description)}</td>
                      <td>
                        {formatBudgetLineAmount(row.allocated_amount, row.currency, row.row_class)}
                      </td>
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
      ) : null}
    </div>
  );
}
