// The detail sheets, which open from any row on any page. They are drawn at the end of the document:
// a box around a row must not restyle or clip them.
import { useState, type ReactNode } from "react";
import { createPortal } from "react-dom";

import type { MediaItem } from "../../api/media";
import { FilmDialog } from "../../components/media/FilmDialog";
import type { FilmEntry } from "../../components/media/filmEntries";
import { MediaDialog } from "../../components/media/MediaDialog";
import { useAnswered } from "../answered";

/** Long enough for the hub's next sync to know the film is in Radarr. */
const ADDED_MS = 24 * 60 * 60_000;

function Portal({ children }: { children: ReactNode }) {
  return createPortal(<div className="media-page media-portal">{children}</div>, document.body);
}

function ListDialog({ film, onClose }: { film: FilmEntry; onClose: () => void }) {
  const [added, add] = useAnswered("media-added");
  return <FilmDialog film={film} added={added.has(film.link)} onAdded={(link) => add(link, ADDED_MS)} onClose={onClose} />;
}

/** `open(item)` shows its sheet; `dialog` is to be drawn by the caller. */
export function useTitleDialog(jellyfinWeb: string | null | undefined) {
  const [item, setItem] = useState<MediaItem | null>(null);
  const dialog = item && (
    <Portal>
      <MediaDialog item={item} jellyfinWeb={jellyfinWeb} onClose={() => setItem(null)} />
    </Portal>
  );
  return { open: setItem, dialog };
}

/** The same for a film or series from the lists. */
export function useListDialog() {
  const [film, setFilm] = useState<FilmEntry | null>(null);
  const dialog = film && (
    <Portal>
      <ListDialog film={film} onClose={() => setFilm(null)} />
    </Portal>
  );
  return { open: setFilm, dialog };
}
