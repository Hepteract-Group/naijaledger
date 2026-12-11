import { useEffect, useState } from "react";
import { describeApiLoadError, type ApiLoadErrorCopy } from "../api/failureMessage";
import { fetchEngineHealth, type EngineHealth } from "../api/health";
import { ApiErrorBanner } from "../components/ApiErrorBanner";

type LoadState =
  | { kind: "loading" }
  | { kind: "ok"; health: EngineHealth }
  | { kind: "error"; copy: ApiLoadErrorCopy };

export function StatusPage() {
  const [state, setState] = useState<LoadState>({ kind: "loading" });

  useEffect(() => {
    let cancelled = false;
    fetchEngineHealth()
      .then((health) => {
        if (!cancelled) {
          setState({ kind: "ok", health });
        }
      })
      .catch((error: unknown) => {
        if (!cancelled) {
          setState({ kind: "error", copy: describeApiLoadError(error) });
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <div className="page">
      <p className="page__kicker">Operations</p>
      <h1 className="page__title">Engine status</h1>
      <p className="page__lede">Live check against the NaijaLedger API health endpoint.</p>
      {state.kind === "loading" && <p>Checking API…</p>}
      {state.kind === "error" && <ApiErrorBanner copy={state.copy} />}
      {state.kind === "ok" && (
        <dl className="status-grid">
          <div>
            <dt>Status</dt>
            <dd>{state.health.status}</dd>
          </div>
          <div>
            <dt>Service</dt>
            <dd>{state.health.service}</dd>
          </div>
          <div>
            <dt>Version</dt>
            <dd>{state.health.version}</dd>
          </div>
        </dl>
      )}
    </div>
  );
}
