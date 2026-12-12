import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { isApiFailure } from "../api/client";
import { describeApiLoadError, type ApiLoadErrorCopy } from "../api/failureMessage";
import { fetchStoryBySlug, toNarrativeStory } from "../api/stories";
import { DataModeBanner } from "../components/DataModeBanner";
import { ScrollyStory } from "../components/ScrollyStory";
import type { NarrativeStory } from "../stories/types";

type LoadState =
  | { kind: "loading" }
  | { kind: "live"; story: NarrativeStory }
  | { kind: "missing" }
  | { kind: "error"; copy: ApiLoadErrorCopy };

export function StoryPage() {
  const { slug = "" } = useParams();
  const [load, setLoad] = useState<LoadState>({ kind: "loading" });

  useEffect(() => {
    let cancelled = false;
    setLoad({ kind: "loading" });
    void fetchStoryBySlug(slug)
      .then((pub) => {
        if (!cancelled) {
          setLoad({ kind: "live", story: toNarrativeStory(pub) });
        }
      })
      .catch((error: unknown) => {
        if (cancelled) {
          return;
        }
        if (isApiFailure(error) && error.status === 404) {
          setLoad({ kind: "missing" });
          return;
        }
        setLoad({ kind: "error", copy: describeApiLoadError(error) });
      });
    return () => {
      cancelled = true;
    };
  }, [slug]);

  if (load.kind === "loading") {
    return (
      <div className="page">
        <h1 className="page__title">Loading story…</h1>
      </div>
    );
  }

  if (load.kind === "missing") {
    return (
      <div className="page">
        <h1 className="page__title">Story not found</h1>
        <p className="page__lede">No published narrative is registered for “{slug}”.</p>
        <Link className="btn btn--ghost" to="/stories">
          Back to stories
        </Link>
      </div>
    );
  }

  if (load.kind === "error") {
    return (
      <div className="page">
        <h1 className="page__title">Story unavailable</h1>
        <DataModeBanner mode="empty" pill="Could not load" message={load.copy.summary} />
        <Link className="btn btn--ghost" to="/stories">
          Back to stories
        </Link>
      </div>
    );
  }

  return (
    <div className="page page--story">
      <ScrollyStory story={load.story} />
    </div>
  );
}
