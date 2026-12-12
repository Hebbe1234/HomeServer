import { posterUrl, type MediaItem } from "../../api/media";

/** A poster tile; a title placeholder stands in when the item has no poster. */
export function MediaPoster({ item, onOpen }: { item: MediaItem; onOpen: (item: MediaItem) => void }) {
  return (
    <button type="button" className="media-tile-button" onClick={() => onOpen(item)}>
    <figure className="media-tile">
      {item.has_poster ? (
        <img className="media-poster" src={posterUrl(item.id)} alt={item.title} loading="lazy" />
      ) : (
        <div className="media-poster media-poster-missing" role="img" aria-label={item.title}>
          {item.title}
        </div>
      )}
      <figcaption className="media-tile-title">
        {item.title}
        {item.year ? <span className="media-tile-year"> {item.year}</span> : null}
      </figcaption>
    </figure>
    </button>
  );
}
