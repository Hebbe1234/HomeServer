import { useCallback, useState } from "react";

import { fetchNotes, fetchNoteTags, type NoteItem, type TagCount } from "../../api/notes";
import { usePolled } from "../../hooks/usePolled";
import { shared } from "../shared";

export const NOTES_POLL_MS = 10 * 60_000;

const unfiltered = shared<NoteItem[]>(() => fetchNotes(null));

export const useNotesOutcome = unfiltered.useOutcome;

/** The notes under a tag (all of them for null; those share one request) and the tag counts. */
export function useNotes(tag: string | null): {
  notes: NoteItem[] | null;
  tags: TagCount[] | null;
  /** This tag could not be listed; `notes` then belong to another one. */
  failed: boolean;
} {
  const [failedTag, setFailedTag] = useState<string | null>(null);
  const load = useCallback(
    (signal: AbortSignal) => {
      return (tag === null ? unfiltered.load() : fetchNotes(tag, signal)).then(
        (list) => {
          if (!signal.aborted) setFailedTag(null);
          return { tag, list };
        },
        (error: unknown) => {
          if (!signal.aborted) setFailedTag(tag);
          throw error;
        },
      );
    },
    [tag],
  );
  const listed = usePolled(load, NOTES_POLL_MS);
  const tags = usePolled(fetchNoteTags, NOTES_POLL_MS);
  // A failed refresh of the tag already shown keeps what is there.
  const failed = tag !== null && failedTag === tag && listed?.tag !== tag;
  return { notes: listed?.list ?? null, tags, failed };
}
