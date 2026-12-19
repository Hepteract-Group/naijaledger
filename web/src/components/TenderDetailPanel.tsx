import { useEffect, useState } from "react";
import type { PublicTender } from "../api/tenders";
import {
  EMPTY_ARCHIVE_LABEL,
  UNAVAILABLE_LABEL,
  formatBiddingWindowSlot,
  formatPortalFieldSlot,
  resolveTenderDrilldown,
  type TenderDrilldownView,
} from "../explore/tenderDrilldown";
import { CommunitySightingsBlock } from "../record/CommunitySightingsBlock";
import { PartyRoleChips } from "./PartyRoleChips";
import { ProvenanceStrip } from "./ProvenanceStrip";

type TenderDetailPanelProps = {
  tender: PublicTender;
  formatAmount: (amount: number | null, currency: string, retrievedOn?: string | null) => string;
};

type Enrichment = { kind: "loading" } | { kind: "ready"; view: TenderDrilldownView };

function displayOrDash(value: string | null | undefined): string {
  const trimmed = value?.trim();
  return trimmed ? trimmed : "—";
}

function awardsSlotLabel(view: TenderDrilldownView | null, loading: boolean): string {
  if (loading || !view) {
    return "Loading…";
  }
  if (!view.awardsApiReady) {
    return UNAVAILABLE_LABEL;
  }
  if (view.awards.length === 0) {
    return EMPTY_ARCHIVE_LABEL;
  }
  return "";
}

export function TenderDetailPanel({ tender, formatAmount }: TenderDetailPanelProps) {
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
              agencyRoles: [],
              ocid: tender.ocid,
              awards: [],
              awardsApiReady: false,
              contractLabel: UNAVAILABLE_LABEL,
              statusLabel: UNAVAILABLE_LABEL,
              portalStatusLabel: formatPortalFieldSlot(tender.portal_status),
              publicationDateLabel: formatPortalFieldSlot(tender.publication_date),
              portalClassLabel: formatPortalFieldSlot(tender.portal_class),
              biddingWindowLabel: formatBiddingWindowSlot(
                tender.bidding_opens_at,
                tender.bidding_closes_at,
              ),
              provenance: null,
              provenanceApiReady: false,
            },
          });
        }
      });
    return () => {
      cancelled = true;
    };
  }, [tender]);

  const view = enrichment.kind === "ready" ? enrichment.view : null;
  const loading = enrichment.kind === "loading";
  const agencyLabel = loading ? "Loading…" : displayOrDash(view?.agencyName);
  const ocidLabel = displayOrDash(view?.ocid ?? tender.ocid);
  const contractLabel = view?.contractLabel ?? UNAVAILABLE_LABEL;
  const statusLabel = view?.statusLabel ?? UNAVAILABLE_LABEL;
  const portalStatusLabel = view?.portalStatusLabel ?? formatPortalFieldSlot(tender.portal_status);
  const publicationDateLabel =
    view?.publicationDateLabel ?? formatPortalFieldSlot(tender.publication_date);
  const portalClassLabel = view?.portalClassLabel ?? formatPortalFieldSlot(tender.portal_class);
  const biddingWindowLabel =
    view?.biddingWindowLabel ??
    formatBiddingWindowSlot(tender.bidding_opens_at, tender.bidding_closes_at);
  const awardsText = awardsSlotLabel(view, loading);
  const showAwardList = Boolean(view?.awardsApiReady && view.awards.length > 0);
  const sightingAwards =
    view?.awards.map((award) => ({
      id: award.id,
      supplierName: award.supplierName === EMPTY_ARCHIVE_LABEL ? "" : award.supplierName,
      placeAddress: award.placeAddress,
    })) ?? [];

  return (
    <>
      <dl className="detail-panel__dl">
        <div>
          <dt>Agency</dt>
          <dd>
            <span>{agencyLabel}</span>
            {!loading && view?.agencyRoles?.length ? (
              <PartyRoleChips roles={view.agencyRoles} label="Agency roles" />
            ) : null}
          </dd>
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
          <dt>Method</dt>
          <dd>{tender.method?.trim() || "—"}</dd>
        </div>
        <div>
          <dt>Portal status</dt>
          <dd>{loading ? "Loading…" : portalStatusLabel}</dd>
        </div>
        <div>
          <dt>Publication date</dt>
          <dd>{loading ? "Loading…" : publicationDateLabel}</dd>
        </div>
        <div>
          <dt>Portal class</dt>
          <dd>{loading ? "Loading…" : portalClassLabel}</dd>
        </div>
        <div>
          <dt>Bidding window</dt>
          <dd>{biddingWindowLabel}</dd>
        </div>
      </dl>

      <section className="record-block" aria-labelledby="award-heading">
        <h2 id="award-heading">Award</h2>
        {showAwardList && view ? (
          <ul className="detail-panel__awards">
            {view.awards.map((award) => (
              <li key={award.id}>
                <span className="detail-panel__award-date">{award.awardedAtLabel}</span>
                <span className="detail-panel__award-supplier">{award.supplierName}</span>
                {award.supplierRoles.length ? (
                  <PartyRoleChips roles={award.supplierRoles} label="Supplier roles" />
                ) : null}
                {award.valueLabel ? (
                  <span className="detail-panel__award-value">{award.valueLabel}</span>
                ) : null}
              </li>
            ))}
          </ul>
        ) : (
          <p>{awardsText}</p>
        )}
      </section>

      <CommunitySightingsBlock
        awardsReady={!loading && Boolean(view?.awardsApiReady)}
        awardsFailed={!loading && view != null && !view.awardsApiReady}
        awards={sightingAwards}
      />

      <section className="record-block" aria-labelledby="contract-heading">
        <h2 id="contract-heading">Contract</h2>
        <p>{loading ? "Loading…" : contractLabel}</p>
        <p className="record-block__hint">{loading ? "Loading…" : statusLabel}</p>
      </section>

      <div className="detail-panel__provenance">
        <ProvenanceStrip
          provenance={view?.provenance ?? null}
          loading={loading}
          unavailable={!loading && view != null && !view.provenanceApiReady}
        />
      </div>
    </>
  );
}
