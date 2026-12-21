import { describe, expect, it } from "vitest";
import type { PublicSighting } from "../api/siteEvidence";
import {
  NO_SIGHTINGS_COPY,
  SIGHTINGS_SOFT_COPY,
  SIGHTINGS_UNAVAILABLE_COPY,
  buildSightingsBlock,
  sightingsCountLabel,
} from "./sightings";

const awardA = {
  id: "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
  supplierName: "ONALAR FARMS AGRO ALLIED LIMITED",
  placeAddress: "Ado-Ekiti",
};
const awardB = {
  id: "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
  supplierName: "",
  placeAddress: null,
};

function sighting(overrides: Partial<PublicSighting> = {}): PublicSighting {
  return {
    id: "cccccccc-cccc-cccc-cccc-cccccccccccc",
    award_id: awardA.id,
    document_id: "dddddddd-dddd-dddd-dddd-dddddddddddd",
    caption: "Cleared strip",
    capture_lat: 7.62,
    capture_lng: 5.22,
    capture_at: "2026-12-03T10:00:00Z",
    created_at: "2026-12-03T11:00:00Z",
    ...overrides,
  };
}

describe("community sightings copy", () => {
  it("keeps the empty and failed-load sentences distinct", () => {
    expect(NO_SIGHTINGS_COPY).toBe("No community sightings yet.");
    expect(SIGHTINGS_UNAVAILABLE_COPY).toBe("Not available yet");
    expect(SIGHTINGS_SOFT_COPY).toBe(
      "Community photos are soft sightings, not a completion verdict.",
    );
  });

  it("renders empty only after awards and sightings succeed with zero photos", () => {
    expect(
      buildSightingsBlock({
        awardsReady: true,
        awardsFailed: false,
        sightingsFailed: false,
        awards: [awardA],
        sightingsByAward: { [awardA.id]: [] },
      }),
    ).toEqual({ kind: "empty" });
    expect(
      buildSightingsBlock({
        awardsReady: true,
        awardsFailed: false,
        sightingsFailed: false,
        awards: [],
        sightingsByAward: {},
      }),
    ).toEqual({ kind: "empty" });
  });

  it("does not claim zero sightings when a read fails", () => {
    expect(
      buildSightingsBlock({
        awardsReady: false,
        awardsFailed: true,
        sightingsFailed: false,
        awards: [],
        sightingsByAward: {},
      }),
    ).toEqual({ kind: "unavailable" });
    expect(
      buildSightingsBlock({
        awardsReady: true,
        awardsFailed: false,
        sightingsFailed: true,
        awards: [awardA],
        sightingsByAward: {},
      }),
    ).toEqual({ kind: "unavailable" });
  });

  it("shows stored gallery fields only and labels supplier when more than one award", () => {
    const block = buildSightingsBlock({
      awardsReady: true,
      awardsFailed: false,
      sightingsFailed: false,
      awards: [awardA, awardB],
      sightingsByAward: {
        [awardA.id]: [sighting()],
        [awardB.id]: [
          sighting({
            id: "eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee",
            award_id: awardB.id,
            caption: null,
            capture_lat: 7.62,
            capture_lng: null,
            capture_at: null,
          }),
        ],
      },
    });
    expect(block.kind).toBe("gallery");
    if (block.kind !== "gallery") {
      return;
    }
    expect(block.countLabel).toBe("2 community sightings");
    expect(block.photos[0]).toMatchObject({
      caption: "Cleared strip",
      dateLabel: "2026-12-03",
      placeAddress: "Ado-Ekiti",
      captureLabel: "7.62, 5.22",
      supplierLabel: "ONALAR FARMS AGRO ALLIED LIMITED",
    });
    expect(block.photos[1]).toMatchObject({
      caption: null,
      dateLabel: null,
      placeAddress: null,
      captureLabel: null,
      supplierLabel: null,
    });
    expect(sightingsCountLabel(1)).toBe("1 community sighting");
    expect(JSON.stringify(block)).not.toMatch(/verified complete/i);
  });
});
