import { useEffect } from "react";

import { writeLastSeen, type NightShift } from "../api/nightShift";
import { applyPrefs, readHidden } from "../api/nightShiftPrefs";
import { plural } from "../components/NightShiftCard";
import { BackLink } from "../components/SourcePage";
import { AWAY_HREF, sourceHref } from "../route";
import { useNightShift } from "../hooks/useNightShift";
import { getSourcePage } from "./registry";

function PageLink({ page }: { page: string }) {
  const def = getSourcePage(page);
  const label = def?.label ?? page;
  return def ? <a href={sourceHref(page)}>{label}</a> : <>{label}</>;
}

const fmt = (n: number): string => n.toLocaleString("en-US");

/** Everything that changed since the owner was last here, grouped; the Day card only links here. */
export default function NightShiftDetailsPage() {
  // `since` is read once by the hook, so marking seen below does not empty what is on screen.
  const data = useNightShift({ always: true });
  useEffect(() => {
    if (data) writeLastSeen(data.until);
  }, [data]);
  return <NightShiftDetails data={data} />;
}

export function NightShiftDetails({ data: all }: { data: NightShift | null }) {
  const data = all && applyPrefs(all, readHidden());
  const bySource = new Map<string, Map<string, number>>();
  for (const n of data?.newRecords ?? []) {
    const kinds = bySource.get(n.page) ?? new Map<string, number>();
    kinds.set(n.kind, (kinds.get(n.kind) ?? 0) + n.count);
    bySource.set(n.page, kinds);
  }
  const sources = [...bySource].map(([page, kinds]) => ({
    page,
    kinds: [...kinds].sort((a, b) => b[1] - a[1]),
    total: [...kinds.values()].reduce((a, b) => a + b, 0),
  }));
  sources.sort((a, b) => b.total - a.total);
  const empty = data && !data.shipped.length && !sources.length && !data.hiccups.length && !data.fieldWarnings.length;

  return (
    <div className="source-page night-shift-details">
      <header className="source-head">
        <BackLink />
        <h1 className="source-title">While you were away</h1>
      </header>
      {!data && <p className="adm-sub">Loading…</p>}
      {empty && <p className="adm-sub">Nothing new since you were last here.</p>}
      {data && data.shipped.length > 0 && (
        <section>
          <h2 className="source-title">Shipped</h2>
          <ul className="night-shift-list">
            {data.shipped.map((s) => (
              <li key={`${s.kind}-${s.number}`}>
                <PageLink page={s.page} /> #{s.number} {s.title}
              </li>
            ))}
          </ul>
        </section>
      )}
      {sources.length > 0 && (
        <section>
          <h2 className="source-title">New records</h2>
          <ul className="night-shift-list">
            {sources.map((s) => (
              <li key={s.page}>
                <PageLink page={s.page} />: {fmt(s.total)} new
                <span className="night-shift-note"> ({s.kinds.map(([k, c]) => `${k} ${fmt(c)}`).join(", ")})</span>
              </li>
            ))}
          </ul>
        </section>
      )}
      {data && (data.hiccups.length > 0 || data.fieldWarnings.length > 0) && (
        <section>
          <h2 className="source-title">Hiccups</h2>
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
        </section>
      )}
      <p className="adm-sub">
        <a href={AWAY_HREF}>Choose what to show</a>
        {all && ` · ${fmt(all.newRecords.reduce((a, n) => a + n.count, 0))} ${plural(2, "record")} in total`}
      </p>
    </div>
  );
}
