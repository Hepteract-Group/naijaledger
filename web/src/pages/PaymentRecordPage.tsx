import { useEffect, useState } from "react";
import { useParams, useSearchParams } from "react-router-dom";
import { isApiFailure } from "../api/client";
import { fetchContract, type PublicContract } from "../api/contracts";
import { describeApiLoadError, type ApiLoadErrorCopy } from "../api/failureMessage";
import { fetchParty } from "../api/parties";
import { fetchPayment, type PublicPayment } from "../api/payments";
import { ApiErrorBanner } from "../components/ApiErrorBanner";
import { SubjectProvenanceStrip } from "../components/SubjectProvenanceStrip";
import {
  BLANK,
  contractSlot,
  formatPaidDay,
  formatPaymentAmount,
  partyNameOrBlank,
  uniquePartyIds,
} from "../payments/helpers";
import { listHrefFromRecord } from "../record/listQuery";
import { MissingRecordPage, RecordPage } from "../record/RecordPage";

type LoadState =
  | { kind: "loading" }
  | { kind: "missing" }
  | { kind: "error"; copy: ApiLoadErrorCopy }
  | {
      kind: "ok";
      payment: PublicPayment;
      contract: PublicContract | null;
      names: Record<string, string>;
    };

const BACK = "Back to payments";
const MISSING = "This payment is not in the archive.";

async function loadPartyNames(ids: readonly string[]): Promise<Record<string, string>> {
  const entries = await Promise.all(
    ids.map(async (id) => {
      try {
        const party = await fetchParty(id);
        const name = party.canonical_name.trim();
        return name ? ([id, name] as const) : null;
      } catch {
        return null;
      }
    }),
  );
  return Object.fromEntries(
    entries.filter((entry): entry is readonly [string, string] => entry != null),
  );
}

export function PaymentRecordPage() {
  const { id = "" } = useParams();
  const [params] = useSearchParams();
  const backHref = listHrefFromRecord("/payments", params.toString(), id);
  const [state, setState] = useState<LoadState>({ kind: "loading" });

  useEffect(() => {
    let cancelled = false;
    setState({ kind: "loading" });
    void fetchPayment(id)
      .then(async (payment) => {
        if (cancelled) {
          return;
        }
        const [names, contract] = await Promise.all([
          loadPartyNames(uniquePartyIds([payment])),
          payment.contract_id
            ? fetchContract(payment.contract_id).catch(() => null)
            : Promise.resolve(null),
        ]);
        if (!cancelled) {
          setState({ kind: "ok", payment, contract, names });
        }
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
      <MissingRecordPage backHref={backHref} backLabel={BACK} kicker="Payment" sentence={MISSING} />
    );
  }

  if (state.kind === "loading") {
    return (
      <RecordPage backHref={backHref} backLabel={BACK} kicker="Payment" title="Loading payment…">
        <p>Loading payment…</p>
      </RecordPage>
    );
  }

  if (state.kind === "error") {
    return (
      <RecordPage backHref={backHref} backLabel={BACK} kicker="Payment" title="Payment">
        <ApiErrorBanner copy={state.copy} />
      </RecordPage>
    );
  }

  const { payment, contract, names } = state;
  const title = payment.purpose?.trim() || "Payment";
  return (
    <RecordPage
      backHref={backHref}
      backLabel={BACK}
      kicker="Payment"
      title={title}
      lede="Public archive record. Blank means this archive does not have that fact yet."
    >
      <dl className="detail-panel__dl" aria-label="This payment">
        <div>
          <dt>Purpose</dt>
          <dd>{payment.purpose?.trim() || BLANK}</dd>
        </div>
        <div>
          <dt>Amount</dt>
          <dd>{formatPaymentAmount(payment.amount, payment.currency)}</dd>
        </div>
        <div>
          <dt>Paid</dt>
          <dd>{formatPaidDay(payment.paid_at)}</dd>
        </div>
        <div>
          <dt>Paid by</dt>
          <dd>{partyNameOrBlank(payment.agency_id, names)}</dd>
        </div>
        <div>
          <dt>Paid to</dt>
          <dd>{partyNameOrBlank(payment.beneficiary_id, names)}</dd>
        </div>
        <div>
          <dt>Contract</dt>
          <dd>{contractSlot(payment.contract_id, contract)}</dd>
        </div>
        <div>
          <dt>Source reference</dt>
          <dd>{payment.source_ref?.trim() || BLANK}</dd>
        </div>
        <div className="detail-panel__quiet">
          <dt>Recorded</dt>
          <dd>{formatPaidDay(payment.created_at)}</dd>
        </div>
        <div className="detail-panel__quiet">
          <dt>Last updated</dt>
          <dd>{formatPaidDay(payment.updated_at)}</dd>
        </div>
        <div className="detail-panel__provenance">
          <SubjectProvenanceStrip kind="payment" subjectId={payment.id} />
        </div>
      </dl>
    </RecordPage>
  );
}
