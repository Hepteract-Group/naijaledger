import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { demoFallbackReason } from "../api/failureMessage";
import { fetchStories } from "../api/stories";
import { DataModeBanner } from "../components/DataModeBanner";
import { listStories } from "../stories/fixtures";
import type { NarrativeStory } from "../stories/types";

type LoadState =
  | { kind: "loading" }
  | { kind: "live"; stories: NarrativeStory[] }
  | { kind: "demo"; stories: NarrativeStory[]; reason: string };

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
            kind: "demo",
            stories: listStories(),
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
            steps: item.steps,
            next: item.next,
          })),
        });
      })
      .catch((error: unknown) => {
        if (cancelled) {
          return;
        }
        setLoad({ kind: "demo", stories: listStories(), reason: demoFallbackReason(error) });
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
        Investigations you can scroll — every claim points at a source. Demo pieces stay labelled
        until a human clears them for publication.
      </p>
      {load.kind === "demo" ? (
        <DataModeBanner mode="demo" message={`Showing demo narratives (${load.reason}).`} />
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
              {story.demo ? <span className="story-index__badge">Demo</span> : null}
            </Link>
            <p className="story-index__lede">{story.lede}</p>
          </li>
        ))}
      </ul>
    </div>
  );
}
