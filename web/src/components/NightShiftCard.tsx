import { useState } from "react";

import { writeLastSeen, type NightShift } from "../api/nightShift";
import { applyPrefs, readHidden } from "../api/nightShiftPrefs";
import { getSourcePage } from "../pages/registry";
import { AWAY_HREF, sourceHref } from "../route";

interface Props {
  data: NightShift | null;
  /** Storage for the last-seen time; defaults to localStorage. */
  storage?: Pick<Storage, "getItem" | "setItem"> | undefined;
}

function plural(count: number, word: string): string {
  return count === 1 ? word : `${word}s`;
}

/** "3 merged, 2 new showings" */
export function summary(data: NightShift): string {
  const parts: string[] = [];
  if (data.shipped.length > 0) parts.push(`${data.shipped.length} merged`);
  const byKind = new Map<string, number>();
  for (const n of data.newRecords) byKind.set(n.kind, (byKind.get(n.kind) ?? 0) + n.count);
  for (const [kind, count] of byKind) parts.push(`${count} new ${plural(count, kind)}`);
  const hiccups = data.hiccups.length + data.fieldWarnings.length;
  if (hiccups > 0) parts.push(`${hiccups} ${plural(hiccups, "hiccup")}`);
  return parts.join(", ");
}

function PageLink({ page }: { page: string }) {
  const def = getSourcePage(page);
  const label = def?.label ?? page;
  return def ? <a href={sourceHref(page)}>{label}</a> : <>{label}</>;
}

/**
 * "While you were away": one calm line, expandable into shipped / new / hiccups. Opening or
 * dismissing it stores the hub's `until` as this browser's last-seen time. Hidden when empty.
 */
export function NightShiftCard({ data: all, storage }: Props) {
  const [open, setOpen] = useState(false);
  const [gone, setGone] = useState(false);
  if (!all || gone) return null;
  const data = applyPrefs(all, readHidden());
  const text = summary(data);
  if (!text) return null;

  const markSeen = () => writeLastSeen(data.until, storage);
  const toggle = () => {
    if (!open) markSeen();
    setOpen(!open);
  };
  const dismiss = () => {
    markSeen();
    setGone(true);
  };

  return (
    <section className="night-shift" aria-label="Night shift">
      <button type="button" className="night-shift-toggle" aria-expanded={open} onClick={toggle}>
        While you were away: {text}
      </button>
      {open && (
        <div className="night-shift-body">
          {data.shipped.length > 0 && (
            <div className="night-shift-group">
              <h3 className="night-shift-group-title">Shipped</h3>
              <ul className="night-shift-list">
                {data.shipped.map((s) => (
                  <li key={`${s.kind}-${s.number}`}>
                    <PageLink page={s.page} /> #{s.number} {s.title}
                  </li>
                ))}
              </ul>
            </div>
          )}
          {data.newRecords.length > 0 && (
            <div className="night-shift-group">
              <h3 className="night-shift-group-title">New</h3>
              <ul className="night-shift-list">
                {data.newRecords.map((n) => (
                  <li key={`${n.page}-${n.kind}`}>
                    <PageLink page={n.page} />: {n.count} new {plural(n.count, n.kind)}
                  </li>
                ))}
              </ul>
            </div>
          )}
          {(data.hiccups.length > 0 || data.fieldWarnings.length > 0) && (
            <div className="night-shift-group">
              <h3 className="night-shift-group-title">Hiccups</h3>
              <ul className="night-shift-list">
                {data.hiccups.map((h) => (
                  <li key={`${h.page}-${h.recovered}`}>
                    <PageLink page={h.page} /> {h.recovered ? "failed, now recovered" : "is failing"}
                    {h.error && <span className="night-shift-note"> ({h.error})</span>}
                  </li>
                ))}
                {data.fieldWarnings.map((w) => (
                  <li key={w}>{w}</li>
                ))}
              </ul>
            </div>
          )}
          <button type="button" className="night-shift-dismiss" onClick={dismiss}>
            Dismiss
          </button>{" "}
          <a className="night-shift-dismiss" href={AWAY_HREF}>
            Choose what to show
          </a>
        </div>
      )}
    </section>
  );
}
