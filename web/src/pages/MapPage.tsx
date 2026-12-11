import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { demoFallbackReason } from "../api/failureMessage";
import { fetchFacets } from "../api/facets";
import { fetchMapStates } from "../api/map";
import { fetchSources } from "../api/sources";
import { CitedSource } from "../components/CitedSource";
import { DataModeBanner } from "../components/DataModeBanner";
import { FacetBar } from "../components/FacetBar";
import { InfoTip } from "../components/InfoTip";
import { NigeriaMap } from "../components/NigeriaMap";
import { geoYearFacetPatch, parseFacetYear, parseGeoYearFacets } from "../explore/facets";
import {
  coverageStats,
  emptyCoverageRows,
  formatArchiveAsOf,
  formatMetricValue,
  hasAnyArchiveSignal,
  hasPositiveMetric,
  listStateMetrics,
  maxMetric,
  maxMetricRow,
  metricLabel,
  rankForMetric,
  topStates,
  type MapMetric,
  type StateMetric,
} from "../map/fixtures";

const DEMO_ROWS = listStateMetrics();
const KNOWN_STATES = DEMO_ROWS.map((row) => ({ code: row.id, name: row.name }));
const STATE_NAME_TO_CODE = new Map(
  KNOWN_STATES.flatMap((row) => [
    [row.code.toUpperCase(), row.code],
    [row.name.toLowerCase(), row.code],
  ]),
);

type LoadState =
  | { kind: "loading" }
  | { kind: "live"; rows: StateMetric[] }
  | { kind: "demo"; rows: StateMetric[]; reason: string };

function resolveSourceStateCode(region: string | null): string | null {
  if (!region) {
    return null;
  }
  const trimmed = region.trim();
  if (!trimmed) {
    return null;
  }
  return (
    STATE_NAME_TO_CODE.get(trimmed.toUpperCase()) ??
    STATE_NAME_TO_CODE.get(trimmed.toLowerCase()) ??
    null
  );
}

export function MapPage() {
  const [params, setParams] = useSearchParams();
  const { state: facetState, year: facetYear } = parseGeoYearFacets(params);
  const focusId = facetState.trim().toUpperCase() || null;
  const yearNum = parseFacetYear(facetYear);
  const [metric, setMetric] = useState<MapMetric>("contract_volume");
  const [selected, setSelected] = useState<StateMetric | null>(null);
  const [load, setLoad] = useState<LoadState>({ kind: "loading" });
  const [facetYears, setFacetYears] = useState<number[]>([]);
  const [sourceStateIds, setSourceStateIds] = useState<ReadonlySet<string>>(new Set());
  const [sourceCount, setSourceCount] = useState(0);

  useEffect(() => {
    let cancelled = false;
    void fetchFacets()
      .then((data) => {
        if (!cancelled) {
          setFacetYears(data.years);
        }
      })
      .catch(() => {
        /* optional */
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    let cancelled = false;
    void fetchSources({ status: "approved", limit: 100 })
      .then((page) => {
        if (cancelled) {
          return;
        }
        const ids = new Set<string>();
        for (const source of page.items) {
          const code = resolveSourceStateCode(source.region);
          if (code) {
            ids.add(code);
          }
        }
        setSourceStateIds(ids);
        setSourceCount(page.count ?? page.items.length);
      })
      .catch(() => {
        /* coverage hints are optional */
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    let cancelled = false;
    setLoad({ kind: "loading" });
    void fetchMapStates({
      year: yearNum,
    })
      .then((page) => {
        if (cancelled) {
          return;
        }
        const rows: StateMetric[] =
          page.items.length === 0
            ? emptyCoverageRows()
            : page.items.map((item) => ({
                id: item.id,
                name: item.name,
                lat: item.lat,
                lng: item.lng,
                contract_volume: item.contract_volume,
                anomaly_density: item.anomaly_density,
                tender_count: item.tender_count,
                open_flag_count: item.open_flag_count,
                ocp_archive_tender_count: item.ocp_archive_tender_count,
                ocp_retrieved_on_min: item.ocp_retrieved_on_min,
                ocp_retrieved_on_max: item.ocp_retrieved_on_max,
                source: "live",
              }));
        setLoad({ kind: "live", rows });
      })
      .catch((error: unknown) => {
        if (cancelled) {
          return;
        }
        setLoad({ kind: "demo", rows: DEMO_ROWS, reason: demoFallbackReason(error) });
      });
    return () => {
      cancelled = true;
    };
  }, [yearNum]);

  const allRows = useMemo(() => (load.kind === "loading" ? [] : load.rows), [load]);
  const rows = useMemo(() => {
    if (!focusId) {
      return allRows;
    }
    return allRows.filter((row) => row.id === focusId);
  }, [allRows, focusId]);
  const archiveHasSignal = load.kind === "live" ? hasAnyArchiveSignal(load.rows) : true;
  const activeMetricHasValues = hasPositiveMetric(allRows, metric);
  // Coverage / Waiting on ingest only when the whole archive is empty — not per toggle.
  const coverageMode = load.kind === "live" && !archiveHasSignal;
  const showRanking = !coverageMode && load.kind !== "loading" && activeMetricHasValues;
  const leaders = useMemo(
    () => (showRanking ? topStates(rows, metric, 5) : []),
    [rows, metric, showRanking],
  );
  const ceiling = useMemo(() => maxMetric(allRows, metric), [allRows, metric]);
  const coverage = useMemo(() => coverageStats(allRows, sourceStateIds), [allRows, sourceStateIds]);
  const legendArchiveNote = useMemo(() => {
    if (metric !== "contract_volume" || coverageMode) {
      return null;
    }
    const peak = maxMetricRow(allRows, metric);
    return peak ? formatArchiveAsOf(peak) : null;
  }, [allRows, metric, coverageMode]);
  const rank =
    selected && showRanking && rows.some((row) => row.id === selected.id)
      ? rankForMetric(rows, metric, selected.id)
      : null;
  const selectedArchiveNote = selected ? formatArchiveAsOf(selected) : null;
  const selectedHasSource = selected ? sourceStateIds.has(selected.id) : false;

  useEffect(() => {
    if (!focusId) {
      return;
    }
    const match = allRows.find((row) => row.id === focusId) ?? null;
    setSelected(match);
  }, [focusId, allRows]);

  const patchParams = (patch: Record<string, string | null>) => {
    const next = new URLSearchParams(params);
    for (const [key, value] of Object.entries(patch)) {
      if (value == null || value === "") {
        next.delete(key);
      } else {
        next.set(key, value);
      }
    }
    setParams(next, { replace: true });
  };

  const onSelectColumn = (row: StateMetric | null) => {
    setSelected(row);
    if (row) {
      patchParams(geoYearFacetPatch({ state: row.id }));
    }
  };

  const yearLabel = yearNum != null ? ` · fiscal year ${yearNum}` : "";
  const bannerMode =
    load.kind === "demo" ? "demo" : load.kind === "live" && coverageMode ? "waiting" : "live";
  const banner =
    load.kind === "live"
      ? coverageMode
        ? sourceCount > 0
          ? `Sources are registered. No tenders archived for these states yet${yearLabel}.`
          : `States are on the map, but no archive value yet${yearLabel}.`
        : !activeMetricHasValues
          ? metric === "anomaly_density"
            ? `Live map · no open questions recorded yet${yearLabel}.`
            : `Live map · no contract value recorded yet for this view${yearLabel}.`
          : `Live map · ${rows.length} ${rows.length === 1 ? "state" : "states"}${yearLabel}`
      : load.kind === "demo"
        ? `Guided sample map (${load.reason}). Year filters need live totals.`
        : "Loading the map…";

  return (
    <div className="page page--map">
      <header className="map-hero">
        <div className="map-hero__copy">
          <h1 className="page__title">Where the money lands</h1>
          <p className="page__lede">
            See where contracting activity concentrates across Nigeria. When the archive is still
            empty, the country stays on screen so you can follow coverage as it fills
            <InfoTip label="Reading the map">
              {coverageMode
                ? "Markers show states. Stronger dots highlight regions with registered sources while tenders catch up."
                : "Taller columns mean higher contract volume or denser open questions, depending on the toggle."}
            </InfoTip>
            .
          </p>
        </div>
        {load.kind === "live" || load.kind === "demo" ? (
          <DataModeBanner mode={bannerMode} message={banner} />
        ) : (
          <p className="page__lede" role="status">
            {banner}
          </p>
        )}
      </header>

      <div className="explore-controls">
        <FacetBar
          state={facetState}
          lga=""
          year={facetYear}
          states={KNOWN_STATES}
          years={facetYears}
          lgas={[]}
          showLga={false}
          showYear={true}
          onChange={(patch) => {
            patchParams(geoYearFacetPatch(patch));
            if (!patch.state) {
              setSelected(null);
            }
          }}
        />
      </div>

      <div className="map-toolbar" role="toolbar" aria-label="Map metrics">
        <div className="map-metric-toggle" role="group" aria-label="Metric">
          {(
            [
              ["contract_volume", "Contract value"],
              ["anomaly_density", "Open questions"],
            ] as const
          ).map(([value, label]) => (
            <button
              key={value}
              type="button"
              className={`map-metric-toggle__btn${metric === value ? " is-active" : ""}`}
              aria-pressed={metric === value}
              onClick={() => setMetric(value)}
            >
              {label}
            </button>
          ))}
        </div>
        <p className="map-toolbar__hint">
          {coverageMode ? (
            <>
              Coverage mode — markers stay visible while <strong>archive value is ₦0</strong>
              {focusId ? " · map focused on selected state" : ""}.
            </>
          ) : (
            <>
              Height and colour encode <strong>{metricLabel(metric).toLowerCase()}</strong>
              {load.kind === "live" ? " (tender value / open-flag density)" : " (demo scale)"}
              {focusId ? " · map focused on selected state" : ""}.
            </>
          )}
        </p>
      </div>

      <div className="map-layout">
        <section className="map-stage" aria-label="Nigeria state map">
          {load.kind === "loading" ? (
            <div className="map-stage__empty" role="status">
              <p>Loading Nigeria…</p>
            </div>
          ) : (
            <NigeriaMap
              metric={metric}
              data={allRows}
              selectedId={selected?.id ?? null}
              focusId={focusId}
              coverageMode={coverageMode}
              sourceStateIds={sourceStateIds}
              onSelect={onSelectColumn}
            />
          )}
          <div className="map-legend" aria-hidden="true">
            {coverageMode ? (
              <>
                <span className="map-legend__label">Awaiting</span>
                <span className="map-legend__ramp map-legend__ramp--coverage" />
                <span className="map-legend__label">Sources registered</span>
              </>
            ) : (
              <>
                <span className="map-legend__label">Low</span>
                <span className={`map-legend__ramp map-legend__ramp--${metric}`} />
                <span className="map-legend__label">
                  High · max{" "}
                  {metric === "contract_volume"
                    ? load.kind === "live"
                      ? `₦${(ceiling / 100).toLocaleString(undefined, { maximumFractionDigits: 0 })}`
                      : String(ceiling)
                    : ceiling.toFixed(2)}
                  {legendArchiveNote ? ` · ${legendArchiveNote}` : ""}
                </span>
              </>
            )}
          </div>
        </section>

        <aside className="map-side">
          <section className="map-panel">
            <h2 className="map-side__title">Selected</h2>
            {selected ? (
              <div className="map-fact">
                <p className="map-fact__place">
                  {selected.name}
                  <span className="map-fact__code">{selected.id}</span>
                </p>
                {coverageMode ? (
                  <>
                    <p className="map-fact__value">No archived tender value yet</p>
                    <p className="map-fact__label">
                      {selectedHasSource
                        ? "Sources linked for this state"
                        : "No state-scoped sources linked yet"}
                    </p>
                  </>
                ) : (
                  <>
                    <p className="map-fact__value">{formatMetricValue(selected, metric)}</p>
                    <p className="map-fact__label">
                      {metricLabel(metric)}
                      {selected.source === "live" ? "" : " (demo)"}
                    </p>
                  </>
                )}
                {selectedArchiveNote ? (
                  <p className="map-fact__archive">{selectedArchiveNote}</p>
                ) : null}
                {rank !== null ? (
                  <p className="map-fact__rank">
                    Rank {rank} of {rows.length}
                  </p>
                ) : null}
                {!coverageMode ? (
                  <dl className="map-fact__secondary">
                    <div>
                      <dt>Contract volume</dt>
                      <dd>{formatMetricValue(selected, "contract_volume")}</dd>
                    </div>
                    <div>
                      <dt>Anomaly density</dt>
                      <dd>{selected.anomaly_density.toFixed(2)}</dd>
                    </div>
                    {selected.tender_count != null ? (
                      <div>
                        <dt>Tenders</dt>
                        <dd>{selected.tender_count}</dd>
                      </div>
                    ) : null}
                    {selected.open_flag_count != null ? (
                      <div>
                        <dt>Open flags</dt>
                        <dd>{selected.open_flag_count} (hypotheses)</dd>
                      </div>
                    ) : null}
                  </dl>
                ) : null}
                <Link
                  className="btn btn--ghost"
                  to={
                    coverageMode
                      ? `/sources?state=${selected.id}`
                      : `/explore?resource=tenders&state=${selected.id}`
                  }
                >
                  {coverageMode
                    ? `Open sources for ${selected.name}`
                    : `Explore tenders in ${selected.name}`}
                </Link>
              </div>
            ) : (
              <p className="map-side__hint">
                {coverageMode
                  ? "Click a state marker to pin detail here."
                  : "Hover a column for a quick read, or click to pin detail here."}
              </p>
            )}
          </section>

          {coverageMode || load.kind === "loading" || !showRanking ? (
            <section className="map-panel">
              <h2 className="map-side__title">Coverage</h2>
              {load.kind === "loading" ? (
                <p className="map-side__hint">Loading coverage…</p>
              ) : (
                <>
                  <dl className="map-coverage">
                    <div>
                      <dt>States with sources</dt>
                      <dd>{coverage.statesWithSources}</dd>
                    </div>
                    <div>
                      <dt>States with tenders</dt>
                      <dd>{coverage.statesWithTenders}</dd>
                    </div>
                    <div>
                      <dt>National archive value</dt>
                      <dd>
                        {load.kind === "live"
                          ? `₦${(coverage.nationalValue / 100).toLocaleString(undefined, {
                              maximumFractionDigits: 0,
                            })}`
                          : "—"}
                      </dd>
                    </div>
                  </dl>
                  <p className="map-side__hint">
                    Rankings appear once states have recorded spend or open questions.
                  </p>
                </>
              )}
            </section>
          ) : (
            <section className="map-panel">
              <h2 className="map-side__title">Top {leaders.length}</h2>
              <ol className="map-rank">
                {leaders.map((row, index) => {
                  const archiveNote = metric === "contract_volume" ? formatArchiveAsOf(row) : null;
                  return (
                    <li key={row.id}>
                      <button
                        type="button"
                        className={`map-rank__btn${selected?.id === row.id ? " is-active" : ""}`}
                        onClick={() => onSelectColumn(row)}
                      >
                        <span className="map-rank__n">{index + 1}</span>
                        <span className="map-rank__name">{row.name}</span>
                        <span className="map-rank__val">
                          {formatMetricValue(row, metric)}
                          {archiveNote ? (
                            <span className="map-rank__archive"> · {archiveNote}</span>
                          ) : null}
                        </span>
                      </button>
                    </li>
                  );
                })}
              </ol>
            </section>
          )}

          <div className="map-side__actions">
            <CitedSource
              citation={{
                id: "map-sources",
                label: "Source registry",
                href: focusId ? `/sources?state=${focusId}` : "/sources",
                kind: "registry",
                note: "Drill to catalogued sources",
              }}
            />
            <Link
              className="btn btn--ghost"
              to={focusId ? `/explore?resource=tenders&state=${focusId}` : "/explore"}
            >
              Open explore
            </Link>
          </div>
        </aside>
      </div>
    </div>
  );
}
