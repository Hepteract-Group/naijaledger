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
    if (error.status >= 500) {
      return {
        summary: "Could not reach the API.",
        showEngineHint: true,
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
  if (error instanceof Error && error.message.trim() !== "") {
    if (/^HTTP \d+$/i.test(error.message.trim())) {
      return "API unavailable";
    }
    return error.message;
  }
  return "API unavailable";
}
