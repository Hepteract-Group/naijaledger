import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { describeApiLoadError, type ApiLoadErrorCopy } from "../api/failureMessage";
import { fetchFacets, type PublicFacets } from "../api/facets";
import { fetchFlags, type PublicFlag } from "../api/flags";
import { fetchParties, type PublicParty } from "../api/parties";
import { fetchSources } from "../api/sources";
import { fetchTenders, type PublicTender } from "../api/tenders";
import { ApiErrorBanner } from "../components/ApiErrorBanner";
import { CitedSource } from "../components/CitedSource";
import { DataModeBanner } from "../components/DataModeBanner";
import { DistributionChart } from "../components/DistributionChart";
import { FacetBar } from "../components/FacetBar";
import { InfoTip } from "../components/InfoTip";
import { NumberedPager } from "../components/NumberedPager";
import { PartyRoleChips } from "../components/PartyRoleChips";
import { SubjectProvenanceStrip } from "../components/SubjectProvenanceStrip";
import { TenderDetailPanel } from "../components/TenderDetailPanel";
import { geoYearFacetPatch, parseFacetYear, parseGeoYearFacets } from "../explore/facets";
import {
  countBy,
  filterByText,
  sortBy,
  tenderMethodDistribution,
  toggleCompareSelection,
  type ExploreResource,
  type SortDir,
} from "../explore/helpers";
import { formatAmountFromKobo } from "../money/format";
import { parseOffset } from "../payments/helpers";

const EXPLORE_PAGE_SIZE = 50;

function placeLabel(row: PublicTender): string {
  return [row.state_code, row.lga].filter(Boolean).join(" · ") || "—";
}

type LoadState =
  | { kind: "loading" }
  | { kind: "error"; copy: ApiLoadErrorCopy }
  | {
      kind: "ok";
      parties: PublicParty[];
      tenders: PublicTender[];
      flags: PublicFlag[];
      total: number;
    };

type Detail =
  | { resource: "parties"; row: PublicParty }
  | { resource: "tenders"; row: PublicTender }
  | { resource: "flags"; row: PublicFlag };

const TAB_LABELS: Record<ExploreResource, string> = {
  parties: "People & orgs",
  tenders: "Contracts",
  flags: "Open questions",
};

function parseResource(value: string | null): ExploreResource {
  if (value === "tenders" || value === "flags" || value === "parties") {
    return value;
  }
  return "parties";
}

/** API amounts are kobo; never label raw minor units as NGN. */
const formatAmount = formatAmountFromKobo;

export function ExplorePage() {
  const [params, setParams] = useSearchParams();
  const resource = parseResource(params.get("resource"));
  const q = params.get("q") ?? "";
  const partyType = params.get("party_type") ?? "";
  const sortKey = params.get("sort") ?? "name";
  const sortDir = (params.get("dir") === "desc" ? "desc" : "asc") as SortDir;
  const { state: facetState, lga: facetLga, year: facetYear } = parseGeoYearFacets(params);
  const offset = parseOffset(params.get("offset"));

  const [state, setState] = useState<LoadState>({ kind: "loading" });
  const [facets, setFacets] = useState<PublicFacets>({ states: [], years: [], lgas: [] });
  const [selected, setSelected] = useState<string[]>([]);
  const [detail, setDetail] = useState<Detail | null>(null);
  const [sourceCount, setSourceCount] = useState<number | null>(null);
  const [ledgerCounts, setLedgerCounts] = useState<{
    parties: number;
    tenders: number;
    flags: number;
  } | null>(null);
  const compareStripRef = useRef<HTMLElement | null>(null);

  const hasActiveFilters = Boolean(q || partyType || facetState || facetLga || facetYear);

  // Parties: server filter on type/q. Tenders: also facets.
  const partyQuery = resource === "parties" ? `${partyType}|${q}` : "";
  const tenderQuery = resource === "tenders" ? `${facetState}|${facetLga}|${facetYear}` : "";

  useEffect(() => {
    let cancelled = false;
    void fetchFacets(facetState ? { state: facetState } : {})
      .then((data) => {
        if (!cancelled && Array.isArray(data.states)) {
          setFacets(data);
        }
      })
      .catch(() => {
        /* facets are optional chrome */
      });
    return () => {
      cancelled = true;
    };
  }, [facetState]);

  useEffect(() => {
    let cancelled = false;
    void Promise.all([
      fetchSources({ limit: 1 }).then((page) => page.total ?? page.count ?? page.items.length),
      fetchParties({ limit: 1 }).then((page) => page.total ?? page.count ?? page.items.length),
      fetchTenders({ limit: 1 }).then((page) => page.total ?? page.count ?? page.items.length),
      fetchFlags({ limit: 1 }).then((page) => page.total ?? page.count ?? page.items.length),
    ])
      .then(([sources, parties, tenders, flags]) => {
        if (cancelled) {
          return;
        }
        setSourceCount(sources);
        setLedgerCounts({ parties, tenders, flags });
      })
      .catch(() => {
        /* banner counts are optional */
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    let cancelled = false;
    setState({ kind: "loading" });
    setSelected([]);
    setDetail(null);

    const load = async () => {
      try {
        if (resource === "parties") {
          const page = await fetchParties({
            party_type: partyType || undefined,
            q: q || undefined,
            limit: EXPLORE_PAGE_SIZE,
            offset,
          });
          if (!cancelled) {
            setState({
              kind: "ok",
              parties: page.items,
              tenders: [],
              flags: [],
              total: page.total,
            });
          }
          return;
        }
        if (resource === "tenders") {
          const yearNum = parseFacetYear(facetYear);
          const page = await fetchTenders({
            limit: EXPLORE_PAGE_SIZE,
            offset,
            state: facetState || undefined,
            lga: facetLga || undefined,
            year: yearNum,
          });
          if (!cancelled) {
            setState({
              kind: "ok",
              parties: [],
              tenders: page.items,
              flags: [],
              total: page.total,
            });
          }
          return;
        }
        const page = await fetchFlags({ limit: EXPLORE_PAGE_SIZE, offset });
        if (!cancelled) {
          setState({
            kind: "ok",
            parties: [],
            tenders: [],
            flags: page.items,
            total: page.total,
          });
        }
      } catch (error: unknown) {
        if (!cancelled) {
          setState({ kind: "error", copy: describeApiLoadError(error) });
        }
      }
    };

    void load();
    return () => {
      cancelled = true;
    };
  }, [resource, partyQuery, partyType, q, tenderQuery, facetState, facetLga, facetYear, offset]);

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

  const parties = useMemo(() => {
    if (state.kind !== "ok") {
      return [];
    }
    return sortBy(state.parties, sortDir, (row) =>
      sortKey === "updated" ? row.updated_at : row.canonical_name,
    );
  }, [state, sortDir, sortKey]);

  const tenders = useMemo(() => {
    if (state.kind !== "ok") {
      return [];
    }
    const filtered = filterByText(state.tenders, q, (row) => `${row.title} ${row.method ?? ""}`);
    return sortBy(filtered, sortDir, (row) => {
      if (sortKey === "value") {
        return row.value_amount;
      }
      if (sortKey === "updated") {
        return row.updated_at;
      }
      return row.title;
    });
  }, [state, q, sortDir, sortKey]);

  const flags = useMemo(() => {
    if (state.kind !== "ok") {
      return [];
    }
    const filtered = filterByText(state.flags, q, (row) => `${row.rule} ${row.severity}`);
    return sortBy(filtered, sortDir, (row) => {
      if (sortKey === "severity") {
        return row.severity;
      }
      if (sortKey === "updated") {
        return row.updated_at;
      }
      return row.rule;
    });
  }, [state, q, sortDir, sortKey]);

  const methodDistribution = useMemo(
    () => tenderMethodDistribution(tenders.map((row) => row.method)),
    [tenders],
  );

  const buckets = useMemo(() => {
    if (resource === "parties") {
      return countBy(parties.map((row) => row.party_type));
    }
    if (resource === "tenders") {
      return methodDistribution.buckets;
    }
    return countBy(flags.map((row) => row.severity));
  }, [resource, parties, flags, methodDistribution.buckets]);

  const compareRows = useMemo(() => {
    if (resource === "parties") {
      return parties.filter((row) => selected.includes(row.id));
    }
    if (resource === "tenders") {
      return tenders.filter((row) => selected.includes(row.id));
    }
    return flags.filter((row) => selected.includes(row.id));
  }, [resource, parties, tenders, flags, selected]);

  // Keep the compare strip in view: it used to sit under a 50-row table (~y 5800).
  useEffect(() => {
    const el = compareStripRef.current;
    if (compareRows.length !== 2 || !el || typeof el.scrollIntoView !== "function") {
      return;
    }
    const reduceMotion =
      typeof window !== "undefined" &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    el.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "nearest" });
  }, [compareRows.length]);

  const rowCount =
    resource === "parties"
      ? parties.length
      : resource === "tenders"
        ? tenders.length
        : flags.length;

  // Contracts/flags text box still filters the current page only; hide archive pager then.
  const clientPageFilterActive =
    (resource === "tenders" || resource === "flags") && Boolean(q.trim());
  const showArchivePager = state.kind === "ok" && state.total > 0 && !clientPageFilterActive;

  const ledgerEmpty =
    ledgerCounts != null &&
    ledgerCounts.parties === 0 &&
    ledgerCounts.tenders === 0 &&
    ledgerCounts.flags === 0;

  const showEmptyPaths = state.kind === "ok" && rowCount === 0 && !hasActiveFilters && ledgerEmpty;
  const showFilteredEmpty = state.kind === "ok" && rowCount === 0 && !showEmptyPaths;
  const showDistribution = rowCount >= 3;
  const showMethodHonesty =
    resource === "tenders" && showDistribution && methodDistribution.statedCount === 0;
  const showMethodChart =
    resource === "tenders" && showDistribution && methodDistribution.statedCount > 0;
  const methodCaption =
    showMethodChart && methodDistribution.statedCount < methodDistribution.totalCount
      ? `${methodDistribution.statedCount} of ${methodDistribution.totalCount} contracts state a method.`
      : undefined;

  return (
    <div className="page page--explore">
      <p className="page__kicker">Explore</p>
      <h1 className="page__title">Follow a trail</h1>
      <p className="page__lede">
        Search the people and organisations behind public contracts. Compare side by side. Open
        questions stay marked as questions, not verdicts
        <InfoTip label="About open questions">
          An open question means something looks unusual and needs human review. It is not an
          accusation.
        </InfoTip>
        .
      </p>

      {ledgerEmpty && ledgerCounts ? (
        <DataModeBanner
          mode="empty"
          message={`${sourceCount ?? 0} sources registered · ${ledgerCounts.parties} people & orgs · ${ledgerCounts.tenders} contracts. Pick a starting path below.`}
        />
      ) : null}

      <div className="explore-tabs-bar">
        <div className="explore-tabs" role="tablist" aria-label="Resource">
          {(
            [
              ["parties", TAB_LABELS.parties],
              ["tenders", TAB_LABELS.tenders],
              ["flags", TAB_LABELS.flags],
            ] as const
          ).map(([id, label]) => (
            <button
              key={id}
              type="button"
              role="tab"
              id={`explore-tab-${id}`}
              aria-controls="explore-tabpanel"
              aria-selected={resource === id}
              className={`explore-tabs__btn${resource === id ? " explore-tabs__btn--active" : ""}`}
              onClick={() =>
                patchParams(
                  {
                    resource: id,
                    party_type: null,
                    q: null,
                    sort: "name",
                    dir: "asc",
                    ...(id === "tenders" ? {} : { state: null, lga: null, year: null }),
                  },
                  true,
                )
              }
            >
              {label}
            </button>
          ))}
        </div>
        <InfoTip label={`What are ${TAB_LABELS[resource]}?`}>
          {resource === "parties"
            ? "The people and organisations in public finance: government agencies, companies, and persons. Each has a canonical name and aliases. Portal class, asset range, and employees are what a state awards portal declared — not CAC / RC / TIN registry facts."
            : resource === "tenders"
              ? "Procurement opportunities posted by an agency — title, method (open, selective, limited, direct), value, and bidding window. Awards and contracts hang off these."
              : "Automated red-flag hypotheses, not proven claims. They mark patterns that need human review before anything is treated as fact."}
        </InfoTip>
      </div>

      {resource === "flags" ? (
        <p className="explore-hypothesis" role="note">
          Open questions are hypotheses with evidence attached — not verdicts.
        </p>
      ) : null}

      {!showEmptyPaths ? (
        <div className="explore-controls">
          {resource === "tenders" ? (
            <FacetBar
              state={facetState}
              lga={facetLga}
              year={facetYear}
              states={facets.states}
              years={facets.years}
              lgas={facets.lgas}
              onChange={(patch) => {
                const next = { ...patch };
                if (patch.state !== undefined && patch.state !== facetState) {
                  next.lga = "";
                }
                patchParams(geoYearFacetPatch(next), true);
              }}
            />
          ) : null}
          {resource === "parties" ? (
            <label className="explore-field">
              <span>Type</span>
              <select
                value={partyType}
                onChange={(event) => patchParams({ party_type: event.target.value || null }, true)}
              >
                <option value="">All</option>
                <option value="agency">Agency</option>
                <option value="company">Company</option>
                <option value="person">Person</option>
              </select>
            </label>
          ) : null}
          <label className="explore-field explore-field--grow">
            <span>{resource === "parties" ? "Name contains" : "Filter"}</span>
            <input
              type="search"
              value={q}
              placeholder={
                resource === "parties"
                  ? "Search canonical name"
                  : resource === "tenders"
                    ? "Filter title or method"
                    : "Filter rule or severity"
              }
              onChange={(event) => patchParams({ q: event.target.value || null }, true)}
            />
          </label>
          <label className="explore-field">
            <span>Sort</span>
            <select value={sortKey} onChange={(event) => patchParams({ sort: event.target.value })}>
              <option value="name">{resource === "flags" ? "Rule" : "Name / title"}</option>
              {resource === "tenders" ? <option value="value">Value</option> : null}
              {resource === "flags" ? <option value="severity">Severity</option> : null}
              <option value="updated">Updated</option>
            </select>
          </label>
          <label className="explore-field">
            <span>Direction</span>
            <select value={sortDir} onChange={(event) => patchParams({ dir: event.target.value })}>
              <option value="asc">Ascending</option>
              <option value="desc">Descending</option>
            </select>
          </label>
        </div>
      ) : null}

      {state.kind === "loading" && <p>Loading {TAB_LABELS[resource].toLowerCase()}…</p>}
      {state.kind === "error" && <ApiErrorBanner copy={state.copy} />}

      {showEmptyPaths ? (
        <div className="explore-empty-hero" id="explore-tabpanel" role="tabpanel">
          <div className="explore-path-list" aria-label="Starting paths">
            <Link className="explore-path-card" to="/sources">
              <strong>1. Meet the sources</strong>
              <span>See which portals we archive before rows exist.</span>
            </Link>
            <Link className="explore-path-card" to="/stories">
              <strong>2. Read a cited story</strong>
              <span>A cited walkthrough. Only human-cleared stories are published.</span>
            </Link>
            <Link className="explore-path-card" to="/map">
              <strong>3. Watch the map fill</strong>
              <span>Coverage view while ingest catches up.</span>
            </Link>
          </div>
          <aside className="explore-legend-card">
            <h2 className="explore-legend-card__title">What these tabs mean</h2>
            <p>
              <strong>People &amp; orgs</strong> — agencies, companies, persons named in public
              finance records.
            </p>
            <p>
              <strong>Contracts</strong> — tenders, awards, and signed contracts from the public
              archive.
            </p>
            <p>
              <strong>Open questions</strong> — automated flags awaiting human review (not
              accusations).
            </p>
          </aside>
        </div>
      ) : null}

      {state.kind === "ok" && !showEmptyPaths ? (
        <div className="explore-grid" id="explore-tabpanel" role="tabpanel">
          <div className="explore-main">
            {rowCount > 0 ? (
              <section
                ref={compareStripRef}
                className={`compare-panel${selected.length > 0 ? " compare-panel--active" : ""}`}
                aria-label="Compare selection"
              >
                <div className="compare-panel__header">
                  <h2 className="compare-panel__title">Compare</h2>
                  {selected.length > 0 ? (
                    <button
                      type="button"
                      className="btn btn--ghost compare-panel__clear"
                      onClick={() => setSelected([])}
                    >
                      Clear selection
                    </button>
                  ) : null}
                </div>
                {compareRows.length === 2 ? (
                  <div className="compare-panel__grid">
                    {compareRows.map((row) => (
                      <div key={row.id} className="compare-panel__card">
                        {"canonical_name" in row ? (
                          <>
                            <p className="compare-panel__kicker">{row.party_type}</p>
                            <p className="compare-panel__name">{row.canonical_name}</p>
                            <p className="compare-panel__meta">
                              Aliases: {row.aliases.length ? row.aliases.join(", ") : "—"}
                            </p>
                          </>
                        ) : null}
                        {"title" in row ? (
                          <>
                            <p className="compare-panel__kicker">{row.method ?? "tender"}</p>
                            <p className="compare-panel__name">{row.title}</p>
                            <p className="compare-panel__meta">Place: {placeLabel(row)}</p>
                            <p className="compare-panel__meta">Year: {row.fiscal_year ?? "—"}</p>
                            <p className="compare-panel__meta">
                              Value:{" "}
                              {formatAmount(row.value_amount, row.currency, row.ocp_retrieved_on)}
                            </p>
                          </>
                        ) : null}
                        {"rule" in row ? (
                          <>
                            <p className="compare-panel__kicker">{row.severity} · hypothesis</p>
                            <p className="compare-panel__name">{row.rule}</p>
                            <p className="compare-panel__meta">
                              Subject: {row.subject_type}/{row.subject_id}
                            </p>
                          </>
                        ) : null}
                      </div>
                    ))}
                  </div>
                ) : (
                  <p className="explore-hint">
                    {selected.length === 1
                      ? "One row selected — check one more to compare side by side."
                      : "Check two rows in the Compare column to see them side by side."}
                  </p>
                )}
              </section>
            ) : null}

            {showFilteredEmpty ? (
              <p className="placeholder">
                {clientPageFilterActive
                  ? `No ${TAB_LABELS[resource].toLowerCase()} on this page match that text. Clear the filter, or use the page controls — the text box only searches the current page.`
                  : hasActiveFilters
                    ? `No ${TAB_LABELS[resource].toLowerCase()} match these filters. Widen the search or clear filters.`
                    : `No ${TAB_LABELS[resource].toLowerCase()} recorded yet.`}
              </p>
            ) : (
              <div className="explore-table-wrap">
                <table className="explore-table">
                  <thead>
                    <tr>
                      <th scope="col">Compare</th>
                      {resource === "parties" ? (
                        <>
                          <th scope="col">Type</th>
                          <th scope="col">Name</th>
                        </>
                      ) : null}
                      {resource === "tenders" ? (
                        <>
                          <th scope="col">Title</th>
                          <th scope="col">Place</th>
                          <th scope="col">Year</th>
                          <th scope="col">Value</th>
                        </>
                      ) : null}
                      {resource === "flags" ? (
                        <>
                          <th scope="col">Severity</th>
                          <th scope="col">Rule</th>
                          <th scope="col">Subject</th>
                        </>
                      ) : null}
                    </tr>
                  </thead>
                  <tbody>
                    {resource === "parties" &&
                      parties.map((row) => (
                        <tr
                          key={row.id}
                          className={detail?.row.id === row.id ? "is-active" : undefined}
                        >
                          <td>
                            <input
                              type="checkbox"
                              checked={selected.includes(row.id)}
                              aria-label={`Compare ${row.canonical_name}`}
                              onChange={() =>
                                setSelected((prev) => toggleCompareSelection(prev, row.id))
                              }
                            />
                          </td>
                          <td>
                            <button
                              type="button"
                              className="linkish"
                              onClick={() => setDetail({ resource: "parties", row })}
                            >
                              {row.party_type}
                            </button>
                          </td>
                          <td>
                            <button
                              type="button"
                              className="linkish"
                              onClick={() => setDetail({ resource: "parties", row })}
                            >
                              {row.canonical_name}
                            </button>
                          </td>
                        </tr>
                      ))}
                    {resource === "tenders" &&
                      tenders.map((row) => (
                        <tr
                          key={row.id}
                          className={detail?.row.id === row.id ? "is-active" : undefined}
                        >
                          <td>
                            <input
                              type="checkbox"
                              checked={selected.includes(row.id)}
                              aria-label={`Compare ${row.title}`}
                              onChange={() =>
                                setSelected((prev) => toggleCompareSelection(prev, row.id))
                              }
                            />
                          </td>
                          <td>
                            <button
                              type="button"
                              className="linkish"
                              onClick={() => setDetail({ resource: "tenders", row })}
                            >
                              {row.title}
                            </button>
                          </td>
                          <td>{placeLabel(row)}</td>
                          <td>{row.fiscal_year ?? "—"}</td>
                          <td>
                            {formatAmount(row.value_amount, row.currency, row.ocp_retrieved_on)}
                          </td>
                        </tr>
                      ))}
                    {resource === "flags" &&
                      flags.map((row) => (
                        <tr
                          key={row.id}
                          className={detail?.row.id === row.id ? "is-active" : undefined}
                        >
                          <td>
                            <input
                              type="checkbox"
                              checked={selected.includes(row.id)}
                              aria-label={`Compare ${row.rule}`}
                              onChange={() =>
                                setSelected((prev) => toggleCompareSelection(prev, row.id))
                              }
                            />
                          </td>
                          <td>{row.severity}</td>
                          <td>
                            <button
                              type="button"
                              className="linkish"
                              onClick={() => setDetail({ resource: "flags", row })}
                            >
                              {row.rule}
                            </button>
                          </td>
                          <td>
                            {row.subject_type}/{row.subject_id.slice(0, 8)}
                          </td>
                        </tr>
                      ))}
                  </tbody>
                </table>
              </div>
            )}
            {showArchivePager ? (
              <NumberedPager
                total={state.total}
                pageSize={EXPLORE_PAGE_SIZE}
                offset={offset}
                label={`${TAB_LABELS[resource]} pages`}
                copy={
                  clientPageFilterActive
                    ? "Pages follow the archive order. The text box and sort apply to this page only."
                    : "Pages follow the archive order. Sort reorders this page only."
                }
                onOffsetChange={(nextOffset) =>
                  patchParams({ offset: nextOffset === 0 ? null : String(nextOffset) })
                }
              />
            ) : null}
          </div>

          <aside className="explore-side">
            {showMethodHonesty ? (
              <section
                className="dist-chart dist-chart--honesty"
                aria-label="How these were bought"
              >
                <h2 className="dist-chart__title">How these were bought</h2>
                <p className="dist-chart__honesty">
                  This source does not publish procurement method yet. We leave it blank rather than
                  guess.
                </p>
              </section>
            ) : null}
            {showMethodChart ? (
              <DistributionChart
                title="How these were bought"
                buckets={buckets}
                caption={methodCaption}
              />
            ) : null}
            {showDistribution && resource !== "tenders" ? (
              <DistributionChart
                title={resource === "parties" ? "Org types" : "Question severity"}
                buckets={buckets}
              />
            ) : null}
            {detail ? (
              <section className="detail-panel" aria-label="Row detail">
                <h2 className="detail-panel__title">Detail</h2>
                {detail.resource === "parties" ? (
                  <dl className="detail-panel__dl">
                    <div>
                      <dt>Name</dt>
                      <dd>{detail.row.canonical_name}</dd>
                    </div>
                    <div>
                      <dt>Type</dt>
                      <dd>{detail.row.party_type}</dd>
                    </div>
                    <div>
                      <dt>Roles</dt>
                      <dd>
                        {detail.row.roles?.length ? (
                          <PartyRoleChips roles={detail.row.roles} />
                        ) : (
                          "—"
                        )}
                      </dd>
                    </div>
                    <div>
                      <dt>Aliases</dt>
                      <dd>{detail.row.aliases.length ? detail.row.aliases.join(", ") : "—"}</dd>
                    </div>
                    <div>
                      <dt>Portal class</dt>
                      <dd>{detail.row.portal_class?.trim() || "—"}</dd>
                    </div>
                    <div>
                      <dt>Portal asset range</dt>
                      <dd>{detail.row.portal_asset_range?.trim() || "—"}</dd>
                    </div>
                    <div>
                      <dt>Portal employees</dt>
                      <dd>{detail.row.portal_employee_count?.trim() || "—"}</dd>
                    </div>
                    <div className="detail-panel__provenance">
                      <SubjectProvenanceStrip kind="party" subjectId={detail.row.id} />
                    </div>
                  </dl>
                ) : null}
                {detail.resource === "tenders" ? (
                  <TenderDetailPanel tender={detail.row} formatAmount={formatAmount} />
                ) : null}
                {detail.resource === "flags" ? (
                  <dl className="detail-panel__dl">
                    <div>
                      <dt>Status</dt>
                      <dd>Hypothesis ({detail.row.status})</dd>
                    </div>
                    <div>
                      <dt>Rule</dt>
                      <dd>{detail.row.rule}</dd>
                    </div>
                    <div>
                      <dt>Severity</dt>
                      <dd>{detail.row.severity}</dd>
                    </div>
                    <div>
                      <dt>Provenance</dt>
                      <dd>Automated open question — needs human review before any claim.</dd>
                    </div>
                  </dl>
                ) : null}
                <CitedSource
                  citation={{
                    id: "explore-sources",
                    label: "Source registry",
                    href: "/sources",
                    kind: "registry",
                    note: "Provenance catalog",
                  }}
                />
                <Link className="btn btn--ghost" to="/sources">
                  Browse sources
                </Link>
              </section>
            ) : null}
          </aside>
        </div>
      ) : null}
    </div>
  );
}
