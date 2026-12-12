import { useEffect, useRef } from "react";

import { posterUrl, type MediaItem } from "../../api/media";

function runtime(min: number | null): string | null {
  if (min === null) return null;
  return min >= 60 ? `${Math.floor(min / 60)} h ${min % 60} min` : `${min} min`;
}

/** Detail sheet for one title: closes with Escape, the close button or a tap outside; Tab stays inside. */
export function MediaDialog({ item, onClose }: { item: MediaItem; onClose: () => void }) {
  const sheet = useRef<HTMLDivElement>(null);
  const closeButton = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    const opener = document.activeElement as HTMLElement | null;
    closeButton.current?.focus();
    return () => opener?.focus?.();
  }, []);

  function onKeyDown(e: React.KeyboardEvent) {
    if (e.key === "Escape") {
      e.stopPropagation();
      onClose();
      return;
    }
    if (e.key !== "Tab") return;
    const focusable = sheet.current?.querySelectorAll<HTMLElement>("button, [href], input, [tabindex]:not([tabindex='-1'])");
    if (!focusable || focusable.length === 0) return;
    const first = focusable[0]!;
    const last = focusable[focusable.length - 1]!;
    if (e.shiftKey && document.activeElement === first) {
      e.preventDefault();
      last.focus();
    } else if (!e.shiftKey && document.activeElement === last) {
      e.preventDefault();
      first.focus();
    }
  }

  const facts = [
    item.kind === "series" ? "Series" : "Film",
    item.year ? String(item.year) : null,
    runtime(item.runtime_min),
    item.official_rating,
    item.rating !== null ? `★ ${item.rating.toFixed(1)}` : null,
  ].filter((f): f is string => f !== null);

  return (
    <div className="media-dialog-backdrop" data-testid="media-dialog-backdrop" onClick={onClose}>
      <div
        ref={sheet}
        className="media-dialog"
        role="dialog"
        aria-modal="true"
        aria-label={item.title}
        onClick={(e) => e.stopPropagation()}
        onKeyDown={onKeyDown}
      >
        <button ref={closeButton} type="button" className="media-dialog-close" onClick={onClose}>
          Close
        </button>
        {item.has_poster && <img className="media-dialog-poster" src={posterUrl(item.id)} alt="" />}
        <h2 className="media-dialog-title">{item.title}</h2>
        <p className="media-dialog-facts">{facts.join(" · ")}</p>
        {item.genres.length > 0 && <p className="media-dialog-genres">{item.genres.join(", ")}</p>}
        {item.overview && <p className="media-dialog-overview">{item.overview}</p>}
      </div>
    </div>
  );
}
