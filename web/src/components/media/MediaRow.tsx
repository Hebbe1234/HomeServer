import type { MediaItem } from "../../api/media";
import { MediaPoster } from "./MediaPoster";

/** One horizontally scrolling shelf of posters. */
export function MediaRow({ title, items, onOpen, wrap }: { title: string; items: MediaItem[]; onOpen: (item: MediaItem) => void; wrap?: boolean }) {
  return (
    <section className="media-row" aria-label={title}>
      <h2 className="media-row-title">{title}</h2>
      <ul className={wrap ? "media-row-list media-row-wrap" : "media-row-list"}>
        {items.map((item) => (
          <li key={item.id} className="media-row-item">
            <MediaPoster item={item} onOpen={onOpen} />
          </li>
        ))}
      </ul>
    </section>
  );
}
