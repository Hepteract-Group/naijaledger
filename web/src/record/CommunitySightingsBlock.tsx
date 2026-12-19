import { useEffect, useState } from "react";
import { fetchAwardSightings, sightingPhotoUrl, type PublicSighting } from "../api/siteEvidence";
import {
  NO_SIGHTINGS_COPY,
  SIGHTINGS_SOFT_COPY,
  SIGHTINGS_UNAVAILABLE_COPY,
  buildSightingsBlock,
  type SightingsAward,
  type SightingsPhoto,
} from "./sightings";

type CommunitySightingsBlockProps = {
  awardsReady: boolean;
  awardsFailed: boolean;
  awards: readonly SightingsAward[];
};

function SightingPhoto({ photo }: { photo: SightingsPhoto }) {
  const [failed, setFailed] = useState(false);
  const alt = photo.caption ?? "Community sighting photo";
  return (
    <figure className="sightings-gallery__item">
      {failed ? (
        <div className="sightings-gallery__blank" aria-hidden="true" />
      ) : (
        <img src={sightingPhotoUrl(photo.id)} alt={alt} onError={() => setFailed(true)} />
      )}
      {photo.supplierLabel ? (
        <figcaption className="sightings-gallery__supplier">{photo.supplierLabel}</figcaption>
      ) : null}
      {photo.dateLabel ? <p className="sightings-gallery__meta">{photo.dateLabel}</p> : null}
      {photo.caption ? <p className="sightings-gallery__meta">{photo.caption}</p> : null}
      {photo.placeAddress ? <p className="sightings-gallery__meta">{photo.placeAddress}</p> : null}
      {photo.captureLabel ? <p className="sightings-gallery__meta">{photo.captureLabel}</p> : null}
    </figure>
  );
}

export function CommunitySightingsBlock({
  awardsReady,
  awardsFailed,
  awards,
}: CommunitySightingsBlockProps) {
  const awardKey = awards.map((award) => award.id).join(",");
  const [sightingsByAward, setSightingsByAward] = useState<Record<string, PublicSighting[]>>({});
  const [sightingsFailed, setSightingsFailed] = useState(false);
  const [sightingsReady, setSightingsReady] = useState(false);

  useEffect(() => {
    if (!awardsReady || awardsFailed) {
      setSightingsReady(false);
      setSightingsFailed(false);
      setSightingsByAward({});
      return;
    }
    let cancelled = false;
    setSightingsReady(false);
    setSightingsFailed(false);
    const ids = awardKey ? awardKey.split(",") : [];
    void Promise.all(
      ids.map(async (awardId) => {
        const rows = await fetchAwardSightings(awardId);
        return [awardId, rows] as const;
      }),
    )
      .then((entries) => {
        if (cancelled) {
          return;
        }
        setSightingsByAward(Object.fromEntries(entries));
        setSightingsReady(true);
      })
      .catch(() => {
        if (!cancelled) {
          setSightingsFailed(true);
          setSightingsReady(true);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [awardKey, awardsReady, awardsFailed]);

  const waitingForSightings = awardsReady && !awardsFailed && !sightingsReady;
  const block = buildSightingsBlock({
    awardsReady: awardsReady && (awardsFailed || sightingsReady),
    awardsFailed,
    sightingsFailed,
    awards,
    sightingsByAward,
  });

  return (
    <section className="record-block" aria-labelledby="community-sightings-heading">
      <h2 id="community-sightings-heading">Community sightings</h2>
      {waitingForSightings || block.kind === "loading" ? <p>Loading…</p> : null}
      {block.kind === "unavailable" ? <p>{SIGHTINGS_UNAVAILABLE_COPY}</p> : null}
      {block.kind === "empty" ? (
        <>
          <p>{NO_SIGHTINGS_COPY}</p>
          <p className="record-block__hint">{SIGHTINGS_SOFT_COPY}</p>
        </>
      ) : null}
      {block.kind === "gallery" ? (
        <>
          <p className="sightings-gallery__count">{block.countLabel}</p>
          <div className="sightings-gallery">
            {block.photos.map((photo) => (
              <SightingPhoto key={photo.id} photo={photo} />
            ))}
          </div>
          <p className="record-block__hint">{SIGHTINGS_SOFT_COPY}</p>
        </>
      ) : null}
    </section>
  );
}
