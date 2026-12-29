import type { NightShift, NightShiftHiccup } from "../../api/nightShift";
import { cut } from "../text";
import { defineSection, type ViewProps } from "../types";
import { useAwayDetails } from "./useAway";
import { More, pageName, PageLink } from "./words";

const MEDIUM_LINES = 5;

const state = (h: NightShiftHiccup) => (h.recovered ? "failed, now recovered" : "is failing");

const count = (data: NightShift) => data.hiccups.length + data.fieldWarnings.length;

function List({ data, limit }: { data: NightShift; limit?: number }) {
  const hiccups = data.hiccups.slice(0, limit);
  const warnings = data.fieldWarnings.slice(0, limit === undefined ? undefined : limit - hiccups.length);
  return (
    <ul className="night-shift-list">
      {hiccups.map((h) => (
        <li key={`${h.page}-${h.recovered}`}>
          <PageLink page={h.page} /> {state(h)}
          {h.error && <span className="night-shift-note"> ({h.error})</span>}
        </li>
      ))}
      {warnings.map((w) => (
        <li key={w}>{w}</li>
      ))}
    </ul>
  );
}

function Mini({ data }: ViewProps<NightShift>) {
  const n = count(data);
  // What still fails goes first.
  const lines = [...data.hiccups]
    .sort((a, b) => Number(a.recovered) - Number(b.recovered))
    .map((h) => `${pageName(h.page)} ${state(h)}`)
    .concat(data.fieldWarnings);
  return (
    <section className="mini-section" aria-label="Hiccups">
      <h2 className="mini-title">Hiccups while away</h2>
      <p className="mini-line">
        {n} {n === 1 ? "hiccup" : "hiccups"}
      </p>
      {lines.slice(0, 2).map((line) => (
        <p className="mini-line" key={line}>
          {cut(line, 48)}
        </p>
      ))}
    </section>
  );
}

function Medium({ data }: ViewProps<NightShift>) {
  return (
    <section aria-label="Hiccups">
      <h2 className="mini-title">Hiccups while away</h2>
      <List data={data} limit={MEDIUM_LINES} />
      <More count={count(data) - MEDIUM_LINES} />
    </section>
  );
}

export default defineSection<NightShift>({
  use: () => {
    const data = useAwayDetails();
    return { data, relevant: !!data && count(data) > 0 };
  },
  Mini,
  Medium,
  Full: ({ data }) => (
    <section>
      <h2 className="source-title">Hiccups</h2>
      <List data={data} />
    </section>
  ),
});
