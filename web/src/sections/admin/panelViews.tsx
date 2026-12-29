import type { ReactNode } from "react";

import { sectionHref } from "../../route";
import { cut } from "../text";

/** The Admin panels are polled every 15 minutes, as the hub's own sources are. */
export const PANEL_POLL_MS = 15 * 60_000;

/** Rows a medium view shows before it links to the full view. */
export const MEDIUM_ROWS = 5;

/** The first names of a list, joined into one cut line. */
export function names(list: string[], count = 2): string {
  return cut(list.slice(0, count).join(", "), 60);
}

/** "All ..." link under a medium view that leaves rows out. */
export function MoreLink({ id, label }: { id: string; label: string }) {
  return (
    <p className="mini-line">
      <a href={sectionHref(id)}>{label}</a>
    </p>
  );
}

// The mini and medium views of the panels whose full view is a component: words and a link only.

export function PanelMini({ title, lines }: { title: string; lines: string[] }) {
  return (
    <section className="mini-section" aria-label={title}>
      <h2 className="mini-title">{title}</h2>
      {lines.map((line, i) => (
        <p key={i} className="mini-line">
          {line}
        </p>
      ))}
    </section>
  );
}

export function PanelMedium({
  id,
  title,
  status,
  rows = [],
  link,
  children,
}: {
  id: string;
  title: string;
  status: string;
  rows?: string[];
  link: string;
  children?: ReactNode;
}) {
  return (
    <section className="adm-dead" aria-label={title}>
      <h2>{title}</h2>
      <p className="adm-sub">{status}</p>
      {children}
      {rows.length > 0 && (
        <ul className="net-list">
          {rows.slice(0, MEDIUM_ROWS).map((row, i) => (
            <li key={i} className="net-item">
              {row}
            </li>
          ))}
        </ul>
      )}
      <p>
        <a href={sectionHref(id)}>{link}</a>
      </p>
    </section>
  );
}
