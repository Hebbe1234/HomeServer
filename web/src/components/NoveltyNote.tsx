import type { Novelty } from "../api/novelty";

/** A quiet line after three low-novelty weeks, with one What's on idea; nothing otherwise. */
export function NoveltyNote({ novelty }: { novelty: Novelty | null }) {
  if (novelty === null || novelty.status !== "ok" || novelty.note === null) return null;
  const nudge = novelty.nudge;
  return (
    <section className="novelty-note" aria-label="Novelty">
      <p className="novelty-note-text">{novelty.note}</p>
      {nudge && (
        <p className="novelty-note-text">
          Something new: {nudge.url ? <a href={nudge.url}>{nudge.title}</a> : nudge.title} at {nudge.venue}
        </p>
      )}
    </section>
  );
}
