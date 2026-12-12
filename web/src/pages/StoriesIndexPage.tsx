import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { demoFallbackReason } from "../api/failureMessage";
import { fetchStories } from "../api/stories";
import { DataModeBanner } from "../components/DataModeBanner";
import type { NarrativeStory } from "../stories/types";

function categoryLabel(category: NonNullable<NarrativeStory["category"]>): string {
  switch (category) {
    case "budget":
      return "Budget";
    case "loan":
      return "Loan";
    case "procurement":
      return "Procurement";
    case "oversight":
      return "Oversight";
    default: {
      const exhaustive: never = category;
      return exhaustive;
    }
  }
}

type LoadState =
  | { kind: "loading" }
  | { kind: "live"; stories: NarrativeStory[] }
  | { kind: "empty"; stories: NarrativeStory[]; reason: string };

export function StoriesIndexPage() {
  const [load, setLoad] = useState<LoadState>({ kind: "loading" });

  useEffect(() => {
    let cancelled = false;
    setLoad({ kind: "loading" });
    void fetchStories()
      .then((page) => {
        if (cancelled) {
          return;
        }
        if (page.items.length === 0) {
          setLoad({
            kind: "empty",
            stories: [],
            reason: "No published stories yet",
          });
          return;
        }
        setLoad({
          kind: "live",
          stories: page.items.map((item) => ({
            slug: item.slug,
            title: item.title,
            lede: item.lede,
            demo: false,
            category: item.category ?? null,
            steps: item.steps,
            next: item.next,
          })),
        });
      })
      .catch((error: unknown) => {
        if (cancelled) {
          return;
        }
        setLoad({ kind: "empty", stories: [], reason: demoFallbackReason(error) });
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const stories = load.kind === "loading" ? [] : load.stories;

  return (
    <div className="page">
      <h1 className="page__title">Stories</h1>
      <p className="page__lede">
        Investigations you can scroll. Every claim points at a source. A human clears each story
        before it is published.
      </p>
      {load.kind === "empty" ? (
        <DataModeBanner
          mode="empty"
          pill={
            load.reason === "No published stories yet" ? "No published stories" : "Could not load"
          }
          message={
            load.reason === "No published stories yet"
              ? "No published stories yet. Cleared stories appear here after human review."
              : `Stories could not load (${load.reason}).`
          }
        />
      ) : null}
      {load.kind === "live" ? (
        <DataModeBanner mode="live" message="Published narratives from the public API." />
      ) : null}
      {load.kind === "loading" ? <p className="page__lede">Loading stories…</p> : null}
      <ul className="story-index">
        {stories.map((story) => (
          <li key={story.slug} className="story-index__item">
            <Link className="story-index__link" to={`/stories/${story.slug}`}>
              <span className="story-index__title">{story.title}</span>
              {story.category ? (
                <span className="story-index__badge">{categoryLabel(story.category)}</span>
              ) : null}
            </Link>
            <p className="story-index__lede">{story.lede}</p>
          </li>
        ))}
      </ul>
    </div>
  );
}
