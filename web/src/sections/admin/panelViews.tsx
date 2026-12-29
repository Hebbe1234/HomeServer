import { sectionHref } from "../../route";

/** The Admin panels are polled every 15 minutes, as the hub's own sources are. */
export const PANEL_POLL_MS = 15 * 60_000;

/** Rows a medium view shows before it links to the full view. */
export const MEDIUM_ROWS = 5;

/** A line for a sidebar: cut to `max` characters with an ellipsis. */
export function cut(text: string, max = 60): string {
  return text.length > max ? `${text.slice(0, max).trimEnd()}…` : text;
}

/** The first names of a list, joined into one cut line. */
export function names(list: string[], count = 2): string {
  return cut(list.slice(0, count).join(", "));
}

/** "All ..." link under a medium view that leaves rows out. */
export function MoreLink({ id, label }: { id: string; label: string }) {
  return (
    <p className="mini-line">
      <a href={sectionHref(id)}>{label}</a>
    </p>
  );
}
