import { useEffect, useState } from "react";
import type { PublicTender } from "../api/tenders";
import {
  EMPTY_ARCHIVE_LABEL,
  formatDurationSlot,
  resolveTenderDrilldown,
  type TenderDrilldownView,
} from "../explore/tenderDrilldown";

type TenderDetailPanelProps = {
  tender: PublicTender;
  formatAmount: (amount: number | null, currency: string, retrievedOn?: string | null) => string;
  formatRetrieved: (value: string | null | undefined) => string | null;
};

type Enrichment = { kind: "loading" } | { kind: "ready"; view: TenderDrilldownView };

function displayOrDash(value: string | null | undefined): string {
  const trimmed = value?.trim();
  return trimmed ? trimmed : "—";
}

export function TenderDetailPanel({
  tender,
  formatAmount,
  formatRetrieved,
}: TenderDetailPanelProps) {
  const [enrichment, setEnrichment] = useState<Enrichment>({ kind: "loading" });

  useEffect(() => {
    let cancelled = false;
    setEnrichment({ kind: "loading" });
    void resolveTenderDrilldown(tender)
      .then((view) => {
        if (!cancelled) {
          setEnrichment({ kind: "ready", view });
        }
      })
      .catch(() => {
        if (!cancelled) {
          setEnrichment({
            kind: "ready",
            view: {
              agencyName: null,
              ocid: tender.ocid,
              awards: [],
              awardsApiReady: false,
              contractLabel: EMPTY_ARCHIVE_LABEL,
              statusLabel: EMPTY_ARCHIVE_LABEL,
              durationLabel: formatDurationSlot(tender.bidding_opens_at, tender.bidding_closes_at),
            },
          });
        }
      });
    return () => {
      cancelled = true;
    };
  }, [tender]);

  const view = enrichment.kind === "ready" ? enrichment.view : null;
  const agencyLabel = enrichment.kind === "loading" ? "Loading…" : displayOrDash(view?.agencyName);
  const ocidLabel = displayOrDash(view?.ocid ?? tender.ocid);
  const contractLabel = view?.contractLabel ?? EMPTY_ARCHIVE_LABEL;
  const statusLabel = view?.statusLabel ?? EMPTY_ARCHIVE_LABEL;
  const durationLabel =
    view?.durationLabel ?? formatDurationSlot(tender.bidding_opens_at, tender.bidding_closes_at);

  return (
    <dl className="detail-panel__dl">
      <div>
        <dt>Title</dt>
        <dd>{tender.title}</dd>
      </div>
      <div>
        <dt>Agency</dt>
        <dd>{agencyLabel}</dd>
      </div>
      <div>
        <dt>OCID</dt>
        <dd className="detail-panel__mono">{ocidLabel}</dd>
      </div>
      <div>
        <dt>Value</dt>
        <dd>{formatAmount(tender.value_amount, tender.currency, tender.ocp_retrieved_on)}</dd>
      </div>
      <div>
        <dt>State / LGA</dt>
        <dd>{[tender.state_code, tender.lga].filter(Boolean).join(" · ") || "—"}</dd>
      </div>
      <div>
        <dt>Year</dt>
        <dd>{tender.fiscal_year ?? "—"}</dd>
      </div>
      <div>
        <dt>Awards</dt>
        <dd>
          {enrichment.kind === "loading" ? (
            "Loading…"
          ) : view && view.awardsApiReady && view.awards.length > 0 ? (
            <ul className="detail-panel__awards">
              {view.awards.map((award) => (
                <li key={award.id}>
                  <span className="detail-panel__award-date">{award.awardedAtLabel}</span>
                  <span className="detail-panel__award-supplier">{award.supplierName}</span>
                  {award.valueLabel ? (
                    <span className="detail-panel__award-value">{award.valueLabel}</span>
                  ) : null}
                </li>
              ))}
            </ul>
          ) : (
            EMPTY_ARCHIVE_LABEL
          )}
        </dd>
      </div>
      <div>
        <dt>Contract</dt>
        <dd>{contractLabel}</dd>
      </div>
      <div>
        <dt>Status</dt>
        <dd>{statusLabel}</dd>
      </div>
      <div>
        <dt>Duration</dt>
        <dd>{durationLabel}</dd>
      </div>
      <div>
        <dt>Provenance</dt>
        <dd>
          {tender.ocp_retrieved_on
            ? `From the public archive · retrieved ${formatRetrieved(tender.ocp_retrieved_on)}`
            : "From the public archive · retrieval date unknown"}
        </dd>
      </div>
    </dl>
  );
}
