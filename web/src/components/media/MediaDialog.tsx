import { posterUrl, type MediaItem } from "../../api/media";
import { JellyfinLink } from "./JellyfinLink";
import { MediaSheet } from "./MediaSheet";

function runtime(min: number | null): string | null {
  if (min === null) return null;
  return min >= 60 ? `${Math.floor(min / 60)} h ${min % 60} min` : `${min} min`;
}

/** Detail sheet for one library title. */
export function MediaDialog({
  item,
  jellyfinWeb,
  onClose,
}: {
  item: MediaItem;
  jellyfinWeb?: string | null | undefined;
  onClose: () => void;
}) {
  const facts = [
    item.kind === "series" ? "Series" : "Film",
    item.year ? String(item.year) : null,
    runtime(item.runtime_min),
    item.official_rating,
    item.rating !== null ? `★ ${item.rating.toFixed(1)}` : null,
  ].filter((f): f is string => f !== null);

  return (
    <MediaSheet label={item.title} onClose={onClose}>
      {item.has_poster && <img className="media-dialog-poster" src={posterUrl(item.id)} alt="" />}
      <h2 className="media-dialog-title">{item.title}</h2>
      <p className="media-dialog-facts">{facts.join(" · ")}</p>
      {item.genres.length > 0 && <p className="media-dialog-genres">{item.genres.join(", ")}</p>}
      {item.overview && <p className="media-dialog-overview">{item.overview}</p>}
      <JellyfinLink web={jellyfinWeb} id={item.id} />
    </MediaSheet>
  );
}
