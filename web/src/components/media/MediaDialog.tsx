import { posterUrl, type MediaItem } from "../../api/media";
import { JellyfinLink } from "./JellyfinLink";
import { MediaSheet } from "./MediaSheet";
import { Credits, length, useDetails } from "./TitleDetails";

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
  const details = useDetails(item.tmdb_id, item.kind);
  const facts = [
    item.kind === "series" ? "Series" : "Film",
    item.year ? String(item.year) : null,
    length(item.runtime_min),
    item.official_rating,
    details?.seasons ? `${details.seasons} season${details.seasons === 1 ? "" : "s"}` : null,
    item.rating !== null ? `★ ${item.rating.toFixed(1)}` : null,
  ].filter((f): f is string => f !== null);

  return (
    <MediaSheet label={item.title} onClose={onClose}>
      {item.has_poster && <img className="media-dialog-poster" src={posterUrl(item.id)} alt="" />}
      <h2 className="media-dialog-title">{item.title}</h2>
      <p className="media-dialog-facts">{facts.join(" · ")}</p>
      {item.genres.length > 0 && <p className="media-dialog-genres">{item.genres.join(", ")}</p>}
      {item.overview && <p className="media-dialog-overview">{item.overview}</p>}
      <Credits details={details} series={item.kind === "series"} />
      <JellyfinLink web={jellyfinWeb} id={item.id} />
    </MediaSheet>
  );
}
