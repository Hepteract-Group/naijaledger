import { useEffect, useState } from "react";
import { useParams, useSearchParams } from "react-router-dom";
import { isApiFailure } from "../api/client";
import { describeApiLoadError, type ApiLoadErrorCopy } from "../api/failureMessage";
import { fetchTender, type PublicTender } from "../api/tenders";
import { ApiErrorBanner } from "../components/ApiErrorBanner";
import { TenderDetailPanel } from "../components/TenderDetailPanel";
import { formatAmountFromKobo } from "../money/format";
import { listHrefFromRecord } from "../record/listQuery";
import { MissingRecordPage, RecordPage } from "../record/RecordPage";

type LoadState =
  | { kind: "loading" }
  | { kind: "missing" }
  | { kind: "error"; copy: ApiLoadErrorCopy }
  | { kind: "ok"; tender: PublicTender };

const BACK = "Back to contracts";
const MISSING = "This contract is not in the archive.";

export function TenderRecordPage() {
  const { id = "" } = useParams();
  const [params] = useSearchParams();
  const backHref = listHrefFromRecord("/explore", params.toString(), id, { resource: "tenders" });
  const [state, setState] = useState<LoadState>({ kind: "loading" });

  useEffect(() => {
    let cancelled = false;
    setState({ kind: "loading" });
    void fetchTender(id)
      .then((tender) => {
        if (!cancelled) {
          setState({ kind: "ok", tender });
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
      <MissingRecordPage
        backHref={backHref}
        backLabel={BACK}
        kicker="Contract"
        sentence={MISSING}
      />
    );
  }

  if (state.kind === "loading") {
    return (
      <RecordPage backHref={backHref} backLabel={BACK} kicker="Contract" title="Loading contract…">
        <p>Loading contract…</p>
      </RecordPage>
    );
  }

  if (state.kind === "error") {
    return (
      <RecordPage backHref={backHref} backLabel={BACK} kicker="Contract" title="Contract">
        <ApiErrorBanner copy={state.copy} />
      </RecordPage>
    );
  }

  return (
    <RecordPage
      backHref={backHref}
      backLabel={BACK}
      kicker="Contract"
      title={state.tender.title}
      lede="Public archive record. Blank means this archive does not have that fact yet."
    >
      <TenderDetailPanel tender={state.tender} formatAmount={formatAmountFromKobo} />
    </RecordPage>
  );
}
