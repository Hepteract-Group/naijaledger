import { FormEvent, useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { demoFallbackReason } from "../api/failureMessage";
import { fetchGraphSubgraph, toGraphDocument, type PublicGraphMatch } from "../api/graph";
import type { ProvenanceSubjectKind } from "../api/provenance";
import { CitedSource } from "../components/CitedSource";
import { DataModeBanner } from "../components/DataModeBanner";
import { FacetBar } from "../components/FacetBar";
import { GraphCanvas } from "../components/GraphCanvas";
import { InfoTip } from "../components/InfoTip";
import { ProvenanceStrip } from "../components/ProvenanceStrip";
import { SubjectProvenanceStrip } from "../components/SubjectProvenanceStrip";
import { geoYearFacetPatch, parseGeoYearFacets } from "../explore/facets";
import { getDemoGraph } from "../graph/fixtures";
import { selectedFactsForNode } from "../graph/selectedFacts";
import {
  toForceGraphData,
  type ForceGraphNode,
  type GraphDocument,
  type GraphNodeKind,
} from "../graph/types";
import { listStateMetrics } from "../map/fixtures";

const KNOWN_STATES = listStateMetrics().map((row) => ({ code: row.id, name: row.name }));
const DEMO_DOC = getDemoGraph();
const ALL_KINDS: GraphNodeKind[] = ["party", "tender", "award", "contract"];

const KIND_OPTIONS: { kind: GraphNodeKind; label: string }[] = [
  { kind: "party", label: "People & orgs" },
  { kind: "tender", label: "Contracts" },
  { kind: "award", label: "Awards" },
  { kind: "contract", label: "Signed deals" },
];

const KIND_BLURB: Record<GraphNodeKind, string> = {
  party: "Agency or company in the procurement graph",
  tender: "Published contracting process",
  award: "Award decision linked to a supplier",
  contract: "Signed contract record",
};

function provenanceKindForNode(kind: GraphNodeKind): ProvenanceSubjectKind | null {
  switch (kind) {
    case "party":
    case "tender":
    case "award":
      return kind;
    case "contract":
      return null;
    default: {
      const _exhaustive: never = kind;
      return _exhaustive;
    }
  }
}

type LoadState =
  | { kind: "loading" }
  | {
      kind: "live";
      doc: GraphDocument;
      matches: PublicGraphMatch[];
      searchUnavailable: boolean;
    }
  | { kind: "demo"; doc: GraphDocument; reason: string };

type StarterMode = "sample" | "live";

export function GraphPage() {
  const [params, setParams] = useSearchParams();
  const { state: facetState } = parseGeoYearFacets(params);
  const seedId = params.get("seed_id") ?? "";
  const submittedQ = params.get("q") ?? "";
  const [load, setLoad] = useState<LoadState>({ kind: "loading" });
  const [selected, setSelected] = useState<ForceGraphNode | null>(null);
  const [query, setQuery] = useState(submittedQ);
  const [starter, setStarter] = useState<StarterMode>("live");
  const [enabledKinds, setEnabledKinds] = useState<GraphNodeKind[]>(ALL_KINDS);

  const kindsKey = enabledKinds.join(",");
  const requestKinds = enabledKinds.length === ALL_KINDS.length ? undefined : enabledKinds;

  useEffect(() => {
    setQuery(submittedQ);
  }, [submittedQ]);

  useEffect(() => {
    let cancelled = false;
    setLoad({ kind: "loading" });
    setSelected(null);
    void fetchGraphSubgraph({
      limit: 80,
      kind: requestKinds,
      state: facetState || undefined,
      q: submittedQ || undefined,
      seed_id: seedId || undefined,
    })
      .then((payload) => {
        if (cancelled) {
          return;
        }
        if (!payload.available) {
          setLoad({
            kind: "demo",
            doc: DEMO_DOC,
            reason: "graph service unavailable",
          });
          setStarter("sample");
          return;
        }
        const doc = toGraphDocument(payload);
        setLoad({
          kind: "live",
          doc,
          matches: payload.matches ?? [],
          searchUnavailable: Boolean(payload.search_unavailable),
        });
        setStarter("live");
      })
      .catch((error: unknown) => {
        if (cancelled) {
          return;
        }
        setLoad({ kind: "demo", doc: DEMO_DOC, reason: demoFallbackReason(error) });
        setStarter("sample");
      });
    return () => {
      cancelled = true;
    };
  }, [facetState, kindsKey, requestKinds, seedId, submittedQ]);

  const emptyLive: GraphDocument = {
    id: "loading",
    title: "Loading",
    demo: false,
    nodes: [],
    links: [],
  };
  const showingSample = starter === "sample" || load.kind === "demo";
  const liveDoc = load.kind === "live" ? load.doc : null;
  const doc =
    load.kind === "loading" ? emptyLive : showingSample ? DEMO_DOC : (liveDoc ?? emptyLive);
  const data = useMemo(() => toForceGraphData(doc), [doc]);
  const focusKinds = useMemo(() => new Set(ALL_KINDS), []);
  const liveAvailable = load.kind === "live";
  const searchUnavailable = load.kind === "live" && load.searchUnavailable;
  const archiveMatches = load.kind === "live" ? load.matches : [];
  const searchPicker =
    load.kind === "live" && archiveMatches.length > 0 && load.doc.nodes.length === 0;
  const liveEmpty =
    load.kind === "live" && load.doc.nodes.length === 0 && !searchUnavailable && !searchPicker;

  const banner =
    load.kind === "loading"
      ? "Loading connections…"
      : showingSample
        ? liveAvailable
          ? "Showing a labelled sample. These are not published claims. Switch to Live network to see the archive."
          : "The live network is unavailable, so here is a labelled sample. These are not published claims."
        : searchUnavailable
          ? "Search could not look through the archive just now. The live network is still up."
          : searchPicker
            ? "Several archive records match. Choose one to draw its stored connections."
            : liveEmpty
              ? "No stored connections match these filters."
              : "Live network of agencies, companies, and contracts";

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

  const related = useMemo(() => {
    if (!selected) {
      return [];
    }
    const ids = new Set<string>();
    for (const link of doc.links) {
      if (link.source === selected.id) {
        ids.add(link.target);
      }
      if (link.target === selected.id) {
        ids.add(link.source);
      }
    }
    return data.nodes.filter((node) => ids.has(node.id));
  }, [data.nodes, doc.links, selected]);

  const toggleKind = (kind: GraphNodeKind) => {
    setEnabledKinds((prev) => {
      if (prev.includes(kind)) {
        if (prev.length === 1) {
          return prev;
        }
        return prev.filter((item) => item !== kind);
      }
      return [...prev, kind];
    });
  };

  const onSearchSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const nextQ = query.trim();
    patchParams({ q: nextQ || null, seed_id: null });
  };

  const chooseMatch = (match: PublicGraphMatch) => {
    patchParams({ seed_id: match.id });
  };

  const exploreHref = selected
    ? selected.kind === "party"
      ? `/explore?resource=parties&q=${encodeURIComponent(selected.name)}`
      : `/explore?resource=tenders&q=${encodeURIComponent(selected.name)}`
    : facetState
      ? `/explore?resource=tenders&state=${facetState}`
      : "/explore";

  return (
    <div className="page page--graph">
      <header className="graph-hero">
        <div className="graph-hero__copy">
          <h1 className="page__title">Who connects to whom</h1>
          <p className="page__lede">
            Touch a node to meet an agency, company, or contract. Pull on the web — patterns of
            winning and spending become easier to follow
            <InfoTip label="How to use the graph">
              Filter by type or state, search the archive, then click a node for a short briefing
              and an Explore link. Sample nodes are teaching aids, not archive rows.
            </InfoTip>
            .
          </p>
        </div>
        {load.kind === "live" || load.kind === "demo" ? (
          <DataModeBanner
            mode={showingSample ? "demo" : liveEmpty || searchUnavailable ? "empty" : "live"}
            message={banner}
            pill={showingSample ? "Guided sample" : undefined}
          />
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
          year=""
          states={KNOWN_STATES}
          years={[]}
          lgas={[]}
          showLga={false}
          showYear={false}
          onChange={(patch) => {
            patchParams({ ...geoYearFacetPatch(patch), seed_id: null });
          }}
        />
      </div>

      {facetState ? (
        <p className="explore-hint">
          Showing stored connections for this state.{" "}
          <Link to={`/explore?resource=tenders&state=${facetState}`}>Open Explore</Link>
        </p>
      ) : null}

      <div className="graph-toolbar">
        <label className="graph-search graph-starter">
          <span>Start from</span>
          <select
            value={showingSample ? "sample" : "live"}
            onChange={(event) => {
              const next = event.target.value as StarterMode;
              if (next === "live" && !liveAvailable) {
                return;
              }
              setStarter(next);
              setSelected(null);
            }}
          >
            <option value="sample">Sample story</option>
            <option value="live" disabled={!liveAvailable}>
              Live network{liveAvailable ? "" : " (unavailable)"}
            </option>
          </select>
        </label>
        <form className="graph-search" onSubmit={onSearchSubmit}>
          <label>
            <span className="sr-only">Search the archive</span>
            <input
              type="search"
              value={query}
              placeholder="Search people, orgs, contracts…"
              onChange={(event) => setQuery(event.target.value)}
            />
          </label>
          <button className="btn btn--ghost" type="submit">
            Search archive
          </button>
        </form>
        <div className="graph-kind-filters" role="group" aria-label="Show node types">
          {KIND_OPTIONS.map(({ kind, label }) => (
            <button
              key={kind}
              type="button"
              className={`graph-kind-chip graph-kind-chip--${kind}${
                enabledKinds.includes(kind) ? " is-active" : ""
              }`}
              aria-pressed={enabledKinds.includes(kind)}
              onClick={() => toggleKind(kind)}
            >
              {label}
            </button>
          ))}
        </div>
      </div>

      {archiveMatches.length > 0 ? (
        <ul className="graph-search-hits" aria-label="Search results">
          {archiveMatches.map((match) => (
            <li key={match.id}>
              <button type="button" onClick={() => chooseMatch(match)}>
                <span className={`graph-kind-dot graph-kind-dot--${match.kind}`} />
                {match.name}
              </button>
            </li>
          ))}
        </ul>
      ) : submittedQ &&
        load.kind === "live" &&
        !searchUnavailable &&
        archiveMatches.length === 0 &&
        liveEmpty ? (
        <p className="explore-hint">No archive records match that search.</p>
      ) : null}

      <div className="graph-layout">
        <section className="graph-stage" aria-label={doc.title}>
          <GraphCanvas
            data={data}
            selectedId={selected?.id ?? null}
            focusKinds={focusKinds}
            onSelect={setSelected}
          />
          <ul className="graph-legend" aria-label="Node legend">
            {KIND_OPTIONS.map(({ kind, label }) => (
              <li key={kind}>
                <span className={`graph-kind-dot graph-kind-dot--${kind}`} />
                {label}
              </li>
            ))}
          </ul>
        </section>

        <aside className="graph-side">
          <section className="graph-panel graph-panel--selected">
            <h2 className="graph-side__title">Selected</h2>
            {selected ? (
              <div className="graph-fact">
                <p className={`graph-fact__kind graph-fact__kind--${selected.kind}`}>
                  {KIND_OPTIONS.find((option) => option.kind === selected.kind)?.label ??
                    selected.kind}
                </p>
                <p className="graph-fact__name">
                  {selected.name}
                  {showingSample ? " (sample)" : ""}
                </p>
                <p className="graph-fact__blurb">{KIND_BLURB[selected.kind]}</p>
                {(() => {
                  const facts = selectedFactsForNode(selected);
                  if (facts.length === 0) {
                    return null;
                  }
                  return (
                    <dl className="graph-fact__props">
                      {facts.map((fact) => (
                        <div key={fact.label} className="graph-fact__prop">
                          <dt>{fact.label}</dt>
                          <dd>{fact.value}</dd>
                        </div>
                      ))}
                    </dl>
                  );
                })()}
                {related.length > 0 ? (
                  <div className="graph-fact__related">
                    <p className="graph-side__title">Connected</p>
                    <ul>
                      {related.map((node) => (
                        <li key={node.id}>
                          <button type="button" onClick={() => setSelected(node)}>
                            <span className={`graph-kind-dot graph-kind-dot--${node.kind}`} />
                            {node.name}
                          </button>
                        </li>
                      ))}
                    </ul>
                  </div>
                ) : (
                  <p className="graph-side__hint">No neighbours in this view yet.</p>
                )}
                {(() => {
                  const provKind = provenanceKindForNode(selected.kind);
                  if (!provKind || showingSample) {
                    return <ProvenanceStrip unavailable />;
                  }
                  return <SubjectProvenanceStrip kind={provKind} subjectId={selected.id} />;
                })()}
                {!showingSample ? (
                  <Link className="btn btn--primary" to={exploreHref}>
                    Open in Explore
                  </Link>
                ) : (
                  <Link className="btn btn--ghost" to="/explore">
                    Open Explore
                  </Link>
                )}
              </div>
            ) : (
              <p className="graph-side__hint">
                Pick a node on the canvas, or search the archive, to see what it connects to.
              </p>
            )}
          </section>

          <section className="graph-panel">
            <h2 className="graph-side__title">How to read</h2>
            <p className="graph-side__hint">
              Green = people/orgs · Blue = tenders · Gold = awards · Grey = signed deals. Drag the
              web. Search looks through the archive; choosing a match draws that record’s stored
              connections.
            </p>
          </section>

          <div className="graph-side__actions">
            <CitedSource
              citation={{
                id: "graph-sources",
                label: "Source registry",
                href: facetState ? `/sources?state=${facetState}` : "/sources",
                kind: "registry",
              }}
            />
          </div>
        </aside>
      </div>
    </div>
  );
}
