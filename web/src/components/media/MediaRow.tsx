import type { MediaItem } from "../../api/media";
import { MediaPoster } from "./MediaPoster";

/** One horizontally scrolling shelf of posters. */
export function MediaRow({ title, items }: { title: string; items: MediaItem[] }) {
  return (
    <section className="media-row" aria-label={title}>
      <h2 className="media-row-title">{title}</h2>
      <ul className="media-row-list">
        {items.map((item) => (
          <li key={item.id} className="media-row-item">
            <MediaPoster item={item} />
          </li>
        ))}
      </ul>
    </section>
  );
}
