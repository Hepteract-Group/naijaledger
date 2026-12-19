import { useEffect, useState } from "react";
import { useParams, useSearchParams } from "react-router-dom";
import { isApiFailure } from "../api/client";
import { describeApiLoadError, type ApiLoadErrorCopy } from "../api/failureMessage";
import { fetchParty, type PublicParty } from "../api/parties";
import { ApiErrorBanner } from "../components/ApiErrorBanner";
import { PartyRoleChips } from "../components/PartyRoleChips";
import { SubjectProvenanceStrip } from "../components/SubjectProvenanceStrip";
import { listHrefFromRecord } from "../record/listQuery";
import { MissingRecordPage, RecordPage } from "../record/RecordPage";

type LoadState =
  | { kind: "loading" }
  | { kind: "missing" }
  | { kind: "error"; copy: ApiLoadErrorCopy }
  | { kind: "ok"; party: PublicParty };

const BACK = "Back to people & orgs";
const MISSING = "This person or organisation is not in the archive.";

export function PartyRecordPage() {
  const { id = "" } = useParams();
  const [params] = useSearchParams();
  const backHref = listHrefFromRecord("/explore", params.toString(), id, { resource: "parties" });
  const [state, setState] = useState<LoadState>({ kind: "loading" });

  useEffect(() => {
    let cancelled = false;
    setState({ kind: "loading" });
    void fetchParty(id)
      .then((party) => {
        if (!cancelled) {
          setState({ kind: "ok", party });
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
        kicker="People & orgs"
        sentence={MISSING}
      />
    );
  }

  if (state.kind === "loading") {
    return (
      <RecordPage
        backHref={backHref}
        backLabel={BACK}
        kicker="People & orgs"
        title="Loading person or organisation…"
      >
        <p>Loading person or organisation…</p>
      </RecordPage>
    );
  }

  if (state.kind === "error") {
    return (
      <RecordPage backHref={backHref} backLabel={BACK} kicker="People & orgs" title="People & orgs">
        <ApiErrorBanner copy={state.copy} />
      </RecordPage>
    );
  }

  const party = state.party;
  return (
    <RecordPage
      backHref={backHref}
      backLabel={BACK}
      kicker="People & orgs"
      title={party.canonical_name}
      lede="Public archive record. Blank means this archive does not have that fact yet."
    >
      <dl className="detail-panel__dl">
        <div>
          <dt>Type</dt>
          <dd>{party.party_type}</dd>
        </div>
        <div>
          <dt>Roles</dt>
          <dd>{party.roles?.length ? <PartyRoleChips roles={party.roles} /> : "—"}</dd>
        </div>
        <div>
          <dt>Aliases</dt>
          <dd>{party.aliases.length ? party.aliases.join(", ") : "—"}</dd>
        </div>
        <div>
          <dt>Portal class</dt>
          <dd>{party.portal_class?.trim() || "—"}</dd>
        </div>
        <div>
          <dt>Portal asset range</dt>
          <dd>{party.portal_asset_range?.trim() || "—"}</dd>
        </div>
        <div>
          <dt>Portal employees</dt>
          <dd>{party.portal_employee_count?.trim() || "—"}</dd>
        </div>
        <div className="detail-panel__provenance">
          <SubjectProvenanceStrip kind="party" subjectId={party.id} />
        </div>
      </dl>
    </RecordPage>
  );
}
