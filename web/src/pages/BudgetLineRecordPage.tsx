import { useEffect, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import {
  fetchBudgetLine,
  fetchBudgetLineProvenance,
  type PublicBudgetLine,
  type PublicBudgetLineProvenance,
} from "../api/budgetLines";
import { isApiFailure } from "../api/client";
import { describeApiLoadError, type ApiLoadErrorCopy } from "../api/failureMessage";
import { fetchPayments } from "../api/payments";
import { ApiErrorBanner } from "../components/ApiErrorBanner";
import { ProvenanceStrip } from "../components/ProvenanceStrip";
import {
  formatBudgetAmount,
  formatBudgetLineAmount,
  formatRecordedDay,
  officeNameOrBlank,
  provenanceByEdge,
  textOrBlank,
} from "../budgetLines/helpers";
import { listHrefFromRecord } from "../record/listQuery";
import { MissingRecordPage, RecordPage } from "../record/RecordPage";

type LoadState =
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

const BACK = "Back to budget lines";
const MISSING = "This budget line is not in the archive.";

export function BudgetLineRecordPage() {
  const { id = "" } = useParams();
  const [params] = useSearchParams();
  const backHref = listHrefFromRecord("/budget-lines", params.toString(), id);
  const [state, setState] = useState<LoadState>({ kind: "loading" });

  useEffect(() => {
    let cancelled = false;
    setState({ kind: "loading" });
    void fetchBudgetLine(id)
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
        setState({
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
          setState({ kind: "missing" });
          return;
        }
        setState({ kind: "error", copy: describeApiLoadError(error) });
      });
    return () => {
      cancelled = true;
    };
  }, [id]);

  if (state.kind === "missing") {
    return (
      <MissingRecordPage
        backHref={backHref}
        backLabel={BACK}
        kicker="Budget line"
        sentence={MISSING}
      />
    );
  }

  if (state.kind === "loading") {
    return (
      <RecordPage
        backHref={backHref}
        backLabel={BACK}
        kicker="Budget line"
        title="Loading budget line…"
      >
        <p>Loading budget line…</p>
      </RecordPage>
    );
  }

  if (state.kind === "error") {
    return (
      <RecordPage backHref={backHref} backLabel={BACK} kicker="Budget line" title="Budget line">
        <ApiErrorBanner copy={state.copy} />
      </RecordPage>
    );
  }

  const { line, provenance, provenanceFailed, hasOfficePayments } = state;
  const edgeSlices = provenance ? provenanceByEdge(provenance) : [];
  const sourceHref = line.source_id ? `/sources/${line.source_id}` : null;
  const title = line.code.trim() || "Budget line";

  return (
    <RecordPage
      backHref={backHref}
      backLabel={BACK}
      kicker="Budget line"
      title={title}
      lede="Public archive record. Blank means this archive does not have that fact yet."
    >
      <section aria-label="This budget line">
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
            <dd>{formatBudgetLineAmount(line.allocated_amount, line.currency, line.row_class)}</dd>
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
            <Link to={`/budget-lines?agency_id=${line.agency_id}`}>
              Other lines for this office
            </Link>
          </p>
          {hasOfficePayments ? (
            <>
              <p>
                <Link to={`/payments?agency_id=${line.agency_id}`}>
                  Payments recorded for this office
                </Link>
              </p>
              <p className="budget-lines-explore__note">
                These payments are recorded for this office. The archive does not show that they
                were paid from this line.
              </p>
            </>
          ) : null}
          {sourceHref && line.source_name ? (
            <p>
              <Link to={sourceHref}>{line.source_name}</Link>
            </p>
          ) : null}
        </div>
      </section>
    </RecordPage>
  );
}
