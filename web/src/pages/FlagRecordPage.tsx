import { useEffect, useState } from "react";
import { useParams, useSearchParams } from "react-router-dom";
import { isApiFailure } from "../api/client";
import { describeApiLoadError, type ApiLoadErrorCopy } from "../api/failureMessage";
import { fetchFlag, type PublicFlag } from "../api/flags";
import { ApiErrorBanner } from "../components/ApiErrorBanner";
import { listHrefFromRecord } from "../record/listQuery";
import { MissingRecordPage, RecordPage } from "../record/RecordPage";

type LoadState =
  | { kind: "loading" }
  | { kind: "missing" }
  | { kind: "error"; copy: ApiLoadErrorCopy }
  | { kind: "ok"; flag: PublicFlag };

const BACK = "Back to open questions";
const MISSING = "This open question is not in the archive.";

export function FlagRecordPage() {
  const { id = "" } = useParams();
  const [params] = useSearchParams();
  const backHref = listHrefFromRecord("/explore", params.toString(), id, { resource: "flags" });
  const [state, setState] = useState<LoadState>({ kind: "loading" });

  useEffect(() => {
    let cancelled = false;
    setState({ kind: "loading" });
    void fetchFlag(id)
      .then((flag) => {
        if (!cancelled) {
          setState({ kind: "ok", flag });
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
        kicker="Open question"
        sentence={MISSING}
      />
    );
  }

  if (state.kind === "loading") {
    return (
      <RecordPage
        backHref={backHref}
        backLabel={BACK}
        kicker="Open question"
        title="Loading open question…"
      >
        <p>Loading open question…</p>
      </RecordPage>
    );
  }

  if (state.kind === "error") {
    return (
      <RecordPage backHref={backHref} backLabel={BACK} kicker="Open question" title="Open question">
        <ApiErrorBanner copy={state.copy} />
      </RecordPage>
    );
  }

  const flag = state.flag;
  return (
    <RecordPage
      backHref={backHref}
      backLabel={BACK}
      kicker="Open question"
      title={flag.rule}
      lede="Automated open question — needs human review before any claim."
    >
      <dl className="detail-panel__dl">
        <div>
          <dt>Status</dt>
          <dd>Hypothesis ({flag.status})</dd>
        </div>
        <div>
          <dt>Severity</dt>
          <dd>{flag.severity}</dd>
        </div>
        <div>
          <dt>Subject</dt>
          <dd>
            {flag.subject_type}/{flag.subject_id}
          </dd>
        </div>
        <div>
          <dt>Provenance</dt>
          <dd>Automated open question — needs human review before any claim.</dd>
        </div>
      </dl>
    </RecordPage>
  );
}
