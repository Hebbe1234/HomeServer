import { posterUrl, type MediaItem } from "../../api/media";
import { JellyfinLink } from "./JellyfinLink";

function runtime(min: number | null): string | null {
  if (min === null || min <= 0) return null;
  return min >= 60 ? `${Math.floor(min / 60)} h ${min % 60} min` : `${min} min`;
}

/** The banner: the poster as backdrop with title, facts and plot. */
export function MediaHero({ item, jellyfinWeb }: { item: MediaItem; jellyfinWeb?: string | null | undefined }) {
  const facts = [
    item.kind === "series" ? "Series" : "Film",
    item.year ? String(item.year) : null,
    runtime(item.runtime_min),
    item.official_rating,
  ].filter((f): f is string => f !== null);
  return (
    <section className="media-hero" aria-label="Featured">
      {item.has_poster && (
        <img className="media-hero-backdrop" src={posterUrl(item.id)} alt="" loading="lazy" />
      )}
      <div className="media-hero-body">
        <h2 className="media-hero-title">{item.title}</h2>
        <p className="media-hero-facts">{facts.join(" · ")}</p>
        {item.genres.length > 0 && <p className="media-hero-genres">{item.genres.join(", ")}</p>}
        {item.overview && <p className="media-hero-overview">{item.overview}</p>}
        <JellyfinLink web={jellyfinWeb} id={item.id} />
      </div>
    </section>
  );
}
