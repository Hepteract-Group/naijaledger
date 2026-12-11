import { useEffect, useState } from "react";
import {
  fetchSubjectProvenance,
  type ProvenanceSubjectKind,
  type PublicProvenance,
} from "../api/provenance";
import { ProvenanceStrip } from "./ProvenanceStrip";

type SubjectProvenanceStripProps = {
  kind: ProvenanceSubjectKind;
  subjectId: string;
  /** Skip fetch (e.g. demo graph sample nodes). */
  disabled?: boolean;
  heading?: string;
};

type LoadState =
  { kind: "loading" } | { kind: "ready"; provenance: PublicProvenance } | { kind: "unavailable" };

export function SubjectProvenanceStrip({
  kind,
  subjectId,
  disabled = false,
  heading,
}: SubjectProvenanceStripProps) {
  const [state, setState] = useState<LoadState>({ kind: "loading" });

  useEffect(() => {
    if (disabled) {
      setState({ kind: "unavailable" });
      return;
    }
    let cancelled = false;
    setState({ kind: "loading" });
    void fetchSubjectProvenance(kind, subjectId)
      .then((provenance) => {
        if (!cancelled) {
          setState({ kind: "ready", provenance });
        }
      })
      .catch(() => {
        if (!cancelled) {
          setState({ kind: "unavailable" });
        }
      });
    return () => {
      cancelled = true;
    };
  }, [kind, subjectId, disabled]);

  return (
    <ProvenanceStrip
      heading={heading}
      provenance={state.kind === "ready" ? state.provenance : null}
      loading={state.kind === "loading"}
      unavailable={state.kind === "unavailable"}
    />
  );
}
