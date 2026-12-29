import { useEffect, useState, type ReactNode } from "react";

import { formatAge } from "../age";
import { fetchNote, fetchNotes, fetchNoteTags, type Note, type NoteItem, type TagCount } from "../api/notes";
import { SourcePage } from "../components/SourcePage";
import { useNow } from "../hooks/useNow";

const WIKILINK_SOURCE = "\\[\\[([^[\\]\\n]+)\\]\\]";

function target(raw: string): string {
  return raw.split("|")[0]!.split("#")[0]!.trim();
}

/**
 * The note text as plain pre-wrapped text. Every piece is a React text node, so nothing in a note
 * is ever parsed as HTML; wikilinks to indexed notes become buttons.
 */
export function NoteText({ note, onOpen }: { note: Note; onOpen: (path: string) => void }) {
  const resolved = new Map(note.links.filter((l) => l.path !== null).map((l) => [l.target, l.path as string]));
  const parts: ReactNode[] = [];
  let last = 0;
  let match: RegExpExecArray | null;
  const wikilink = new RegExp(WIKILINK_SOURCE, "g");
  while ((match = wikilink.exec(note.text)) !== null) {
    const path = resolved.get(target(match[1]!));
    parts.push(note.text.slice(last, match.index));
    if (path) {
      parts.push(
        <button key={match.index} type="button" className="note-link" onClick={() => onOpen(path)}>
          {match[1]}
        </button>,
      );
    } else {
      parts.push(match[0]);
    }
    last = match.index + match[0].length;
  }
  parts.push(note.text.slice(last));
  return <div className="note-text" style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{parts}</div>;
}

function TagChips({ tags, active, onPick }: { tags: TagCount[]; active: string | null; onPick: (t: string | null) => void }) {
  if (tags.length === 0) return null;
  return (
    <div className="note-tags" role="group" aria-label="Tags">
      {tags.map((t) => (
        <button
          key={t.tag}
          type="button"
          className={`note-tag${active === t.tag ? " note-tag-active" : ""}`}
          aria-pressed={active === t.tag}
          onClick={() => onPick(active === t.tag ? null : t.tag)}
        >
          #{t.tag} {t.count}
        </button>
      ))}
    </div>
  );
}

interface ViewProps {
  notes: NoteItem[];
  tags: TagCount[];
  tag: string | null;
  onTag: (tag: string | null) => void;
  open: Note | null;
  openError: boolean;
  onOpen: (path: string) => void;
  onClose: () => void;
  now: Date;
}

export function NotesView({ notes, tags, tag, onTag, open, openError, onOpen, onClose, now }: ViewProps) {
  return (
    <SourcePage label="Notes" now={now} empty={notes.length === 0 && !open} emptyText="No notes indexed yet.">
      {open ? (
        <article className="note-view" aria-label={open.title}>
          <button type="button" className="note-back" onClick={onClose}>
            ← All notes
          </button>
          <h2>{open.title}</h2>
          <p className="note-meta">
            {open.path}, {formatAge(open.mtime, now)} ago
            {open.tags.length > 0 ? `, ${open.tags.map((t) => `#${t}`).join(" ")}` : ""}
          </p>
          <NoteText note={open} onOpen={onOpen} />
          {open.backlinks.length > 0 && (
            <section aria-label="Backlinks">
              <h3>Linked from</h3>
              <ul>
                {open.backlinks.map((b) => (
                  <li key={b.path}>
                    <button type="button" className="note-link" onClick={() => onOpen(b.path)}>
                      {b.title}
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </article>
      ) : (
        <>
          {openError && <p role="alert">That note could not be opened.</p>}
          <TagChips tags={tags} active={tag} onPick={onTag} />
          <ul className="note-list">
            {notes.map((n) => (
              <li key={n.path}>
                <button type="button" className="note-link" onClick={() => onOpen(n.path)}>
                  {n.title}
                </button>
                <span className="note-meta"> {formatAge(n.mtime, now)} ago</span>
              </li>
            ))}
          </ul>
        </>
      )}
    </SourcePage>
  );
}

export default function NotesPage() {
  const now = useNow();
  const [notes, setNotes] = useState<NoteItem[]>([]);
  const [tags, setTags] = useState<TagCount[]>([]);
  const [tag, setTag] = useState<string | null>(null);
  const [open, setOpen] = useState<Note | null>(null);
  const [openError, setOpenError] = useState(false);
  const [error, setError] = useState(false);

  useEffect(() => {
    const ctl = new AbortController();
    fetchNoteTags(ctl.signal).then(setTags, () => undefined);
    return () => ctl.abort();
  }, []);

  useEffect(() => {
    const ctl = new AbortController();
    fetchNotes(tag, ctl.signal).then(
      (list) => {
        setNotes(list);
        setError(false);
      },
      () => {
        if (!ctl.signal.aborted) setError(true);
      },
    );
    return () => ctl.abort();
  }, [tag]);

  const onOpen = (path: string) => {
    fetchNote(path).then(
      (note) => {
        setOpen(note);
        setOpenError(false);
      },
      () => setOpenError(true),
    );
  };

  if (error) return <SourcePage label="Notes" now={now} error empty={false} />;
  return (
    <NotesView
      notes={notes}
      tags={tags}
      tag={tag}
      onTag={setTag}
      open={open}
      openError={openError}
      onOpen={onOpen}
      onClose={() => setOpen(null)}
      now={now}
    />
  );
}
