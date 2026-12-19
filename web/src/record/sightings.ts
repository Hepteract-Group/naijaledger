import type { PublicSighting } from "../api/siteEvidence";

export const NO_SIGHTINGS_COPY = "No community sightings yet.";
export const SIGHTINGS_UNAVAILABLE_COPY = "Not available yet";
export const SIGHTINGS_SOFT_COPY = "Community photos are soft sightings, not a completion verdict.";

export type SightingsAward = {
  id: string;
  supplierName: string;
  placeAddress: string | null;
};

export type SightingsPhoto = {
  id: string;
  awardId: string;
  caption: string | null;
  dateLabel: string | null;
  placeAddress: string | null;
  captureLabel: string | null;
  supplierLabel: string | null;
};

export type SightingsBlock =
  | { kind: "loading" }
  | { kind: "unavailable" }
  | { kind: "empty" }
  | { kind: "gallery"; photos: SightingsPhoto[]; countLabel: string };

function dateOnly(value: string | null | undefined): string | null {
  const trimmed = value?.trim();
  if (!trimmed) {
    return null;
  }
  return trimmed.slice(0, 10) || null;
}

function captureLabel(lat: number | null, lng: number | null): string | null {
  if (lat == null || lng == null) {
    return null;
  }
  return `${lat}, ${lng}`;
}

export function sightingsCountLabel(count: number): string {
  return count === 1 ? "1 community sighting" : `${count} community sightings`;
}

export function buildSightingsBlock(input: {
  awardsReady: boolean;
  awardsFailed: boolean;
  sightingsFailed: boolean;
  awards: readonly SightingsAward[];
  sightingsByAward: Readonly<Record<string, readonly PublicSighting[]>>;
}): SightingsBlock {
  if (!input.awardsReady && !input.awardsFailed) {
    return { kind: "loading" };
  }
  if (input.awardsFailed || input.sightingsFailed) {
    return { kind: "unavailable" };
  }
  const photos: SightingsPhoto[] = [];
  const awardsWithPhotos = input.awards.filter(
    (award) => (input.sightingsByAward[award.id] ?? []).length > 0,
  );
  const labelBySupplier = awardsWithPhotos.length > 1;
  for (const award of input.awards) {
    const rows = input.sightingsByAward[award.id] ?? [];
    for (const row of rows) {
      const supplier = award.supplierName.trim();
      photos.push({
        id: row.id,
        awardId: award.id,
        caption: row.caption?.trim() || null,
        dateLabel: dateOnly(row.capture_at),
        placeAddress: award.placeAddress?.trim() || null,
        captureLabel: captureLabel(row.capture_lat, row.capture_lng),
        supplierLabel: labelBySupplier ? supplier || null : null,
      });
    }
  }
  if (photos.length === 0) {
    return { kind: "empty" };
  }
  return { kind: "gallery", photos, countLabel: sightingsCountLabel(photos.length) };
}
