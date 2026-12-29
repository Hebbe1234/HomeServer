import { useId, useState, type ReactNode } from "react";

import { formatAge } from "../../age";
import { fetchNote, type Note, type NoteItem, type TagCount } from "../../api/notes";
import { useSectionNow } from "../PageData";
import { defineSection, type ViewProps } from "../types";
import { useNotes } from "./useNotes";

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

interface Data {
  notes: NoteItem[];
  tags: TagCount[];
  tag: string | null;
  onTag: (tag: string | null) => void;
  now: Date;
}

function Notes({ data: { notes, tags, tag, onTag, now } }: ViewProps<Data>) {
  const [open, setOpen] = useState<Note | null>(null);
  const [openError, setOpenError] = useState(false);
  const backlinks = useId();

  const onOpen = (path: string) => {
    fetchNote(path).then(
      (note) => {
        setOpen(note);
        setOpenError(false);
      },
      () => setOpenError(true),
    );
  };

  if (open) {
    return (
      <article className="note-view" aria-label={open.title}>
        <button type="button" className="note-back" onClick={() => setOpen(null)}>
          ← All notes
        </button>
        <h2>{open.title}</h2>
        <p className="note-meta">
          {open.path}, {formatAge(open.mtime, now)} ago
          {open.tags.length > 0 ? `, ${open.tags.map((t) => `#${t}`).join(" ")}` : ""}
        </p>
        <NoteText note={open} onOpen={onOpen} />
        {open.backlinks.length > 0 && (
          <section aria-label="Backlinks" id={backlinks}>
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
    );
  }
  return (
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
  );
}

function Mini({ data: { notes, now } }: ViewProps<Data>) {
  const latest = [...notes].sort((a, b) => new Date(b.mtime).getTime() - new Date(a.mtime).getTime())[0];
  return (
    <section className="mini-section" aria-label="Notes">
      <h2 className="mini-title">Notes</h2>
      <p className="mini-line">{notes.length} {notes.length === 1 ? "note" : "notes"}</p>
      {latest && (
        <p className="mini-line">
          Latest: {latest.title}, {formatAge(latest.mtime, now)} ago
        </p>
      )}
    </section>
  );
}

export default defineSection<Data>({
  use: () => {
    const now = useSectionNow();
    const [tag, onTag] = useState<string | null>(null);
    const { notes, tags } = useNotes(tag);
    return {
      data: notes ? { notes, tags: tags ?? [], tag, onTag, now } : null,
      relevant: notes !== null && (notes.length > 0 || tag !== null),
    };
  },
  Mini,
  Medium: Notes,
  Full: Notes,
});
