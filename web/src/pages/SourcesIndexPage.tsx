import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { describeApiLoadError, type ApiLoadErrorCopy } from "../api/failureMessage";
import { fetchFacets, type PublicFacets } from "../api/facets";
import { fetchSources, type PublicSource } from "../api/sources";
import { ApiErrorBanner } from "../components/ApiErrorBanner";
import { FacetBar } from "../components/FacetBar";
import { NumberedPager } from "../components/NumberedPager";
import { geoYearFacetPatch, parseGeoYearFacets } from "../explore/facets";
import { parseOffset } from "../payments/helpers";

const SOURCES_PAGE_SIZE = 50;

type LoadState =
  | { kind: "loading" }
  | { kind: "ok"; sources: PublicSource[]; total: number }
  | { kind: "error"; copy: ApiLoadErrorCopy };

export function SourcesIndexPage() {
  const [params, setParams] = useSearchParams();
  const { state: facetState } = parseGeoYearFacets(params);
  const offset = parseOffset(params.get("offset"));
  const [state, setState] = useState<LoadState>({ kind: "loading" });
  const [facets, setFacets] = useState<PublicFacets>({ states: [], years: [], lgas: [] });

  useEffect(() => {
    let cancelled = false;
    void fetchFacets()
      .then((data) => {
        if (!cancelled && Array.isArray(data.states)) {
          setFacets(data);
        }
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    let cancelled = false;
    setState({ kind: "loading" });
    fetchSources({
      status: "approved",
      state: facetState || undefined,
      limit: SOURCES_PAGE_SIZE,
      offset,
    })
      .then((page) => {
        if (!cancelled) {
          setState({ kind: "ok", sources: page.items, total: page.total });
        }
      })
      .catch((error: unknown) => {
        if (!cancelled) {
          setState({ kind: "error", copy: describeApiLoadError(error) });
        }
      });
    return () => {
      cancelled = true;
    };
  }, [facetState, offset]);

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

  return (
    <div className="page">
      <h1 className="page__title">Sources</h1>
      <p className="page__lede">
        Approved entries in the public source registry. Filter by state when region is set on the
        source.
      </p>

      <div className="explore-controls">
        <FacetBar
          state={facetState}
          lga=""
          year=""
          states={facets.states}
          years={[]}
          lgas={[]}
          showLga={false}
          showYear={false}
          onChange={(patch) => patchParams(geoYearFacetPatch(patch), true)}
        />
      </div>

      {state.kind === "loading" && <p>Loading sources…</p>}
      {state.kind === "error" && <ApiErrorBanner copy={state.copy} />}
      {state.kind === "ok" && state.sources.length === 0 && (
        <p className="placeholder">
          No approved sources match. Widen the state filter or register sources, then refresh.
        </p>
      )}
      {state.kind === "ok" && state.sources.length > 0 && (
        <ul className="source-list">
          {state.sources.map((source) => (
            <li key={source.id} className="source-list__item">
              <Link className="source-list__link" to={`/sources/${source.id}`}>
                <span className="source-list__name">{source.name}</span>
                <span className="source-list__meta">
                  {source.category} · {source.region ?? source.jurisdiction} ·{" "}
                  {source.health_status}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
      {state.kind === "ok" && state.total > 0 ? (
        <NumberedPager
          total={state.total}
          pageSize={SOURCES_PAGE_SIZE}
          offset={offset}
          label="Sources pages"
          onOffsetChange={(nextOffset) =>
            patchParams({ offset: nextOffset === 0 ? null : String(nextOffset) })
          }
        />
      ) : null}
    </div>
  );
}
