type CommunitySightingsStripProps = {
  label: string;
  placeAddress?: string | null;
  corroborated?: boolean;
};

/**
 * Soft civic copy for crowdsourced photos. Never says "verified complete".
 */
export function CommunitySightingsStrip({
  label,
  placeAddress,
  corroborated = false,
}: CommunitySightingsStripProps) {
  const trimmedPlace = placeAddress?.trim() || null;
  return (
    <div
      className={
        corroborated
          ? "community-sightings community-sightings--corroborated"
          : "community-sightings"
      }
      role="status"
    >
      <p className="community-sightings__label">{label}</p>
      {trimmedPlace ? (
        <p className="community-sightings__place">Near {trimmedPlace}</p>
      ) : null}
      <p className="community-sightings__hint">
        Community photos are soft sightings, not a completion verdict.
      </p>
    </div>
  );
}
