import { Link } from "react-router-dom";
import type { PublicProvenance } from "../api/provenance";
import { toProvenanceStripModel } from "../provenance/format";

type ProvenanceStripProps = {
  provenance?: PublicProvenance | null;
  loading?: boolean;
  unavailable?: boolean;
  /** Compact label above the strip (default: Provenance). */
  heading?: string;
};

export function ProvenanceStrip({
  provenance = null,
  loading = false,
  unavailable = false,
  heading = "Provenance",
}: ProvenanceStripProps) {
  const model = toProvenanceStripModel(provenance, { loading, unavailable });

  return (
    <section className="provenance-strip" aria-label={heading}>
      <h3 className="provenance-strip__heading">{heading}</h3>
      {model.kind === "loading" ? (
        <p className="provenance-strip__state">Loading provenance…</p>
      ) : null}
      {model.kind === "unavailable" ? (
        <p className="provenance-strip__state provenance-strip__state--muted">
          Provenance not available yet
        </p>
      ) : null}
      {model.kind === "missing" ? (
        <p className="provenance-strip__state provenance-strip__state--missing">
          Provenance missing
        </p>
      ) : null}
      {model.kind === "present" ? (
        <div className="provenance-strip__body">
          <p className="provenance-strip__source">
            {model.sourceHref ? (
              <Link to={model.sourceHref}>{model.sourceName}</Link>
            ) : (
              <span>{model.sourceName}</span>
            )}
            {model.documentTitle ? (
              <span className="provenance-strip__title"> · {model.documentTitle}</span>
            ) : null}
          </p>
          <p className="provenance-strip__meta">
            <span className="provenance-strip__chip">{model.formatLabel}</span>
            {model.shaShort ? (
              <span className="provenance-strip__chip provenance-strip__mono">
                sha {model.shaShort}
              </span>
            ) : null}
            {model.derivation ? (
              <span className="provenance-strip__chip">{model.derivation}</span>
            ) : null}
            {model.confidenceLabel ? (
              <span className="provenance-strip__chip">{model.confidenceLabel} confidence</span>
            ) : null}
          </p>
          {model.archiveNote ? (
            <p className="provenance-strip__archive">{model.archiveNote}</p>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}
