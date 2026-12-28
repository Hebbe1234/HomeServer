import type { Nature } from "../api/nature";
import { ReadLocally } from "./ReadLocally";

/** One quiet line about what was logged nearby; nothing when stale or nothing is notable. */
export function NatureNote({ nature }: { nature: Nature | null }) {
  if (nature === null || nature.status !== "ok" || nature.note === null) return null;
  return (
    <section className="nature-note" aria-label="Nature">
      <p className="nature-note-text">{nature.note}</p>
      {nature.top_species
        .filter((s) => s.ark_url)
        .map((s) => (
          <p key={s.species} className="nature-note-text">
            {s.name_da ?? s.species} <ReadLocally url={s.ark_url} />
          </p>
        ))}
    </section>
  );
}
