import type { NightShift } from "../../api/nightShift";
import { defineSection, type ViewProps } from "../types";
import { useAwayDetails } from "./useAway";
import { bySource, fmt, More, pageName, PageLink, type SourceRecords } from "./words";

const MEDIUM_SOURCES = 5;

function List({ sources }: { sources: SourceRecords[] }) {
  return (
    <ul className="night-shift-list">
      {sources.map((s) => (
        <li key={s.page}>
          <PageLink page={s.page} />: {fmt(s.total)} new
          <span className="night-shift-note"> ({s.kinds.map(([k, c]) => `${k} ${fmt(c)}`).join(", ")})</span>
        </li>
      ))}
    </ul>
  );
}

function Mini({ data }: ViewProps<NightShift>) {
  const sources = bySource(data);
  const total = sources.reduce((a, s) => a + s.total, 0);
  return (
    <section className="mini-section" aria-label="New records">
      <h2 className="mini-title">New while away</h2>
      <p className="mini-line">
        {fmt(total)} new {total === 1 ? "record" : "records"}
      </p>
      {sources.slice(0, 2).map((s) => (
        <p className="mini-line" key={s.page}>
          {pageName(s.page)} {fmt(s.total)}
        </p>
      ))}
    </section>
  );
}

function Medium({ data }: ViewProps<NightShift>) {
  const sources = bySource(data);
  return (
    <section aria-label="New records">
      <h2 className="mini-title">New while away</h2>
      <List sources={sources.slice(0, MEDIUM_SOURCES)} />
      <More count={sources.length - MEDIUM_SOURCES} />
    </section>
  );
}

export default defineSection<NightShift>({
  use: () => {
    const data = useAwayDetails();
    return { data, relevant: !!data && data.newRecords.length > 0 };
  },
  Mini,
  Medium,
  Full: ({ data }) => (
    <section>
      <h2 className="source-title">New records</h2>
      <List sources={bySource(data)} />
    </section>
  ),
});
