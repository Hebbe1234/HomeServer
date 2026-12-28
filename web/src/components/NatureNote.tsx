import type { Nature } from "../api/nature";

/** One quiet line about what was logged nearby; nothing when stale or nothing is notable. */
export function NatureNote({ nature }: { nature: Nature | null }) {
  if (nature === null || nature.status !== "ok" || nature.note === null) return null;
  return (
    <section className="nature-note" aria-label="Nature">
      <p className="nature-note-text">{nature.note}</p>
    </section>
  );
}
