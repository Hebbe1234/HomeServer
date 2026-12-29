import { useCallback } from "react";

import { fetchNotes, fetchNoteTags, type NoteItem, type TagCount } from "../../api/notes";
import { usePolled } from "../../hooks/usePolled";
import { shared } from "../shared";

export const NOTES_POLL_MS = 10 * 60_000;

const unfiltered = shared<NoteItem[]>(() => fetchNotes(null));

export const useNotesOutcome = unfiltered.useOutcome;

/** The notes under a tag (all of them for null; those share one request) and the tag counts. */
export function useNotes(tag: string | null): { notes: NoteItem[] | null; tags: TagCount[] | null } {
  const tagged = useCallback((signal: AbortSignal) => fetchNotes(tag, signal), [tag]);
  const notes = usePolled(tag === null ? unfiltered.load : tagged, NOTES_POLL_MS);
  const tags = usePolled(fetchNoteTags, NOTES_POLL_MS);
  return { notes, tags };
}
