import type { ReadingItem } from "../../api/readingList";

export function OfflineLinks({ item }: { item: ReadingItem }) {
  if (!item.offline) return null;
  const base = `/instapaper/${encodeURIComponent(item.id)}/offline`;
  return (
    <span className="ip-offline">
      <a href={`${base}?format=html`} target="_blank" rel="noopener noreferrer">
        offline copy
      </a>
      <a href={base} target="_blank" rel="noopener noreferrer" aria-label={`Text of ${item.title}`}>
        text
      </a>
    </span>
  );
}
