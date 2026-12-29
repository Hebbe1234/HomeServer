// The mini and medium views the Admin panels share: words and a link, never a form or an action.
import type { ReactNode } from "react";

import { sectionHref } from "../../route";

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

const SHOWN = 3;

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
          {rows.slice(0, SHOWN).map((row, i) => (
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
