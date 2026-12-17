import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { fetchBudgetLines } from "../api/budgetLines";
import { isApiFailure } from "../api/client";
import { describeApiLoadError, type ApiLoadErrorCopy } from "../api/failureMessage";
import { fetchSource, type PublicSource } from "../api/sources";
import { ApiErrorBanner } from "../components/ApiErrorBanner";
import { CitedSource } from "../components/CitedSource";

type BudgetLinesProbe = "yes" | "no" | "unknown";

type LoadState =
  | { kind: "loading" }
  | { kind: "ok"; source: PublicSource; budgetLines: BudgetLinesProbe }
  | { kind: "missing" }
  | { kind: "error"; copy: ApiLoadErrorCopy };

export function SourceDetailPage() {
  const { id = "" } = useParams();
  const [state, setState] = useState<LoadState>({ kind: "loading" });

  useEffect(() => {
    let cancelled = false;
    if (!id) {
      setState({ kind: "missing" });
      return;
    }
    fetchSource(id)
      .then(async (source) => {
        let budgetLines: BudgetLinesProbe = "unknown";
        try {
          const page = await fetchBudgetLines({ source_id: source.id, limit: 1 });
          budgetLines = page.items.length > 0 ? "yes" : "no";
        } catch {
          budgetLines = "unknown";
        }
        if (!cancelled) {
          setState({ kind: "ok", source, budgetLines });
        }
      })
      .catch((error: unknown) => {
        if (!cancelled) {
          if (isApiFailure(error) && error.status === 404) {
            setState({ kind: "missing" });
            return;
          }
          setState({ kind: "error", copy: describeApiLoadError(error) });
        }
      });
    return () => {
      cancelled = true;
    };
  }, [id]);

  if (state.kind === "loading") {
    return (
      <div className="page">
        <p>Loading source…</p>
      </div>
    );
  }

  if (state.kind === "missing") {
    return (
      <div className="page">
        <h1 className="page__title">Source not found</h1>
        <p className="page__lede">No registry entry for this id.</p>
        <Link className="btn btn--ghost" to="/sources">
          Back to sources
        </Link>
      </div>
    );
  }

  if (state.kind === "error") {
    return (
      <div className="page">
        <h1 className="page__title">Source</h1>
        <ApiErrorBanner copy={state.copy} showEngineHint={false} />
        <Link className="btn btn--ghost" to="/sources">
          Back to sources
        </Link>
      </div>
    );
  }

  const { source, budgetLines } = state;
  return (
    <div className="page">
      <p className="source-detail__back">
        <Link to="/sources">← Sources</Link>
      </p>
      <h1 className="page__title">{source.name}</h1>
      <p className="page__lede">
        {source.category} · {source.jurisdiction}
        {source.region ? ` · ${source.region}` : ""}
      </p>
      <dl className="detail-panel__dl source-detail__dl">
        <div>
          <dt>URL</dt>
          <dd>
            <a href={source.url} rel="noreferrer" target="_blank">
              {source.url}
            </a>
          </dd>
        </div>
        <div>
          <dt>Format</dt>
          <dd>{source.format}</dd>
        </div>
        <div>
          <dt>Fetch method</dt>
          <dd>{source.fetch_method}</dd>
        </div>
        <div>
          <dt>Status</dt>
          <dd>{source.status}</dd>
        </div>
        <div>
          <dt>Health</dt>
          <dd>{source.health_status}</dd>
        </div>
        <div>
          <dt>Expected cadence</dt>
          <dd>{source.expected_cadence == null ? "—" : `${source.expected_cadence} seconds`}</dd>
        </div>
        <div>
          <dt>Updated</dt>
          <dd>{new Date(source.updated_at).toLocaleString()}</dd>
        </div>
      </dl>
      <p className="placeholder">
        Archived document bytes remain a follow-up. Citations and dossier export are available from
        Stories.
      </p>
      <CitedSource
        citation={{
          id: "source-self",
          label: source.name,
          href: source.url,
          kind: source.category,
          note: "Original registry URL",
        }}
      />
      {budgetLines === "yes" ? (
        <section className="source-detail__budget">
          <h2>Budget lines from this source</h2>
          <p>Open the archived federal budget lines taken from this source.</p>
        </section>
      ) : null}
      {budgetLines === "unknown" ? (
        <p className="placeholder">
          Could not check whether this source has budget lines. Try again in a moment.
        </p>
      ) : null}
      <div className="method-cta">
        <Link className="btn btn--ghost" to="/sources">
          All sources
        </Link>
        {budgetLines === "yes" ? (
          <Link className="btn btn--primary" to={`/budget-lines?source_id=${source.id}`}>
            Explore the budget lines
          </Link>
        ) : null}
        {budgetLines === "no" ? (
          <Link className="btn btn--primary" to="/explore">
            Explore data
          </Link>
        ) : null}
      </div>
    </div>
  );
}
