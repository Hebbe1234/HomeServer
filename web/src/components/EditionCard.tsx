import type { Edition } from "../api/edition";
import { EDITION_HREF } from "../route";

/** Day screen card linking to the page; absent while the edition is disabled or not yet built. */
export function EditionCard({ edition }: { edition: Edition | null }) {
  if (edition === null) return null;
  const n = edition.stories.length;
  return (
    <section className="edition-card" aria-label="The Edition">
      <a className="edition-card-link" href={EDITION_HREF}>
        {edition.title}
      </a>
      <p className="edition-card-text">{n === 1 ? "1 story" : `${n} stories`}</p>
    </section>
  );
}
