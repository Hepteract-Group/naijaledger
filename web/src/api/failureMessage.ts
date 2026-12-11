import { isApiFailure } from "./client";

export type ApiLoadErrorCopy = {
  /** Plain-language summary; never includes raw `HTTP NNN`. */
  summary: string;
  /** When true, UI may append local `make dev-engine` guidance. */
  showEngineHint: boolean;
};

/**
 * Map an API/network failure to citizen-facing error-banner copy.
 * Rate limits must not be diagnosed as “engine down”.
 */
export function describeApiLoadError(error: unknown): ApiLoadErrorCopy {
  if (isApiFailure(error)) {
    if (error.status === 429) {
      return {
        summary: "Too many requests right now. Wait a moment and try again.",
        showEngineHint: false,
      };
    }
    // Engine answered with an error — do not diagnose as “engine down”.
    if (error.status >= 500) {
      return {
        summary: "The API hit a server error. Try again in a moment.",
        showEngineHint: false,
      };
    }
    return {
      summary: "The API could not complete this request.",
      showEngineHint: false,
    };
  }

  // fetch() network failures (connection refused, DNS, offline)
  return {
    summary: "Could not reach the API.",
    showEngineHint: true,
  };
}

/**
 * Short plain-language reason for DEMO / data-mode banners.
 * Never embeds raw status codes like `HTTP 429`.
 */
export function demoFallbackReason(error: unknown): string {
  if (isApiFailure(error)) {
    if (error.status === 429) {
      return "rate limited — try again shortly";
    }
    if (error.status >= 500) {
      return "API temporarily unavailable";
    }
    return "API request failed";
  }
  // Network / parse / unknown errors: never surface browser or parser text.
  return "API unavailable";
}
