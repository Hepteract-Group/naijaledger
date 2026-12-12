import { describe, expect, it } from "vitest";

import { apiFailure } from "./client";
import { demoFallbackReason, describeApiLoadError } from "./failureMessage";

describe("describeApiLoadError", () => {
  it("treats 429 as rate-limited without an engine hint", () => {
    expect(describeApiLoadError(apiFailure(429))).toEqual({
      summary: "Too many requests right now. Wait a moment and try again.",
      showEngineHint: false,
    });
  });

  it("treats 5xx as a server error without engine-start advice", () => {
    expect(describeApiLoadError(apiFailure(503))).toEqual({
      summary: "The API hit a server error. Try again in a moment.",
      showEngineHint: false,
    });
    expect(describeApiLoadError(apiFailure(500)).showEngineHint).toBe(false);
  });

  it("keeps unreachable-engine guidance for network failures", () => {
    expect(describeApiLoadError(new TypeError("Failed to fetch"))).toEqual({
      summary: "Could not reach the API.",
      showEngineHint: true,
    });
  });

  it("does not suggest starting the engine for other 4xx", () => {
    expect(describeApiLoadError(apiFailure(404)).showEngineHint).toBe(false);
    expect(describeApiLoadError(apiFailure(400)).summary).not.toMatch(/make dev-engine/i);
  });
});

describe("demoFallbackReason", () => {
  it("uses plain language for 429 instead of HTTP status codes", () => {
    const reason = demoFallbackReason(apiFailure(429));
    expect(reason).toMatch(/rate limited/i);
    expect(reason).not.toMatch(/HTTP/i);
    expect(reason).not.toMatch(/429/);
  });

  it("does not leak browser or parser Error.message into data-mode banners", () => {
    expect(demoFallbackReason(new Error("HTTP 503"))).toBe("API unavailable");
    expect(demoFallbackReason(new Error("Failed to fetch"))).toBe("API unavailable");
    expect(
      demoFallbackReason(new TypeError("NetworkError when attempting to fetch resource.")),
    ).toBe("API unavailable");
  });
});
