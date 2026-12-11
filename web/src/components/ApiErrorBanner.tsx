import type { ApiLoadErrorCopy } from "../api/failureMessage";

type ApiErrorBannerProps = {
  copy: ApiLoadErrorCopy;
  /** Override default engine hint (e.g. Source detail keeps a quieter message). */
  showEngineHint?: boolean;
};

export function ApiErrorBanner({ copy, showEngineHint }: ApiErrorBannerProps) {
  const hint = showEngineHint ?? copy.showEngineHint;
  return (
    <p className="banner-error">
      {copy.summary}
      {hint ? (
        <>
          {" "}
          Start the engine with <code>make dev-engine</code>.
        </>
      ) : null}
    </p>
  );
}
