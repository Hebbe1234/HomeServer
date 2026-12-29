import type { ReactNode } from "react";

/** A mini view: a short title and at most three short lines. Empty lines are dropped. */
export function MiniView({ title, lines }: { title: string; lines: (string | null | undefined | false)[] }): ReactNode {
  const shown = lines.filter((line): line is string => typeof line === "string" && line !== "").slice(0, 3);
  return (
    <section className="mini-section" aria-label={title}>
      <h2 className="mini-title">{title}</h2>
      {shown.map((line, i) => (
        <p key={i} className="mini-line">
          {line}
        </p>
      ))}
    </section>
  );
}

/** HH:MM in local time, as the cards write it. */
export function clock(iso: string): string {
  return new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).format(new Date(iso));
}
