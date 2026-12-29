import type { NightShift, NightShiftShipped } from "../../api/nightShift";
import { cut } from "../text";
import { defineSection, type ViewProps } from "../types";
import { useAwayDetails } from "./useAway";
import { More, PageLink } from "./words";

const MEDIUM_ITEMS = 5;

function List({ items }: { items: NightShiftShipped[] }) {
  return (
    <ul className="night-shift-list">
      {items.map((s) => (
        <li key={`${s.kind}-${s.number}`}>
          <PageLink page={s.page} /> #{s.number} {s.title}
        </li>
      ))}
    </ul>
  );
}

function Mini({ data }: ViewProps<NightShift>) {
  const n = data.shipped.length;
  return (
    <section className="mini-section" aria-label="Shipped while away">
      <h2 className="mini-title">Shipped while away</h2>
      <p className="mini-line">
        {n} {n === 1 ? "change" : "changes"} shipped
      </p>
      {data.shipped.slice(0, 2).map((s) => (
        <p className="mini-line" key={`${s.kind}-${s.number}`}>
          {cut(`#${s.number} ${s.title}`, 48)}
        </p>
      ))}
    </section>
  );
}

function Medium({ data }: ViewProps<NightShift>) {
  return (
    <section aria-label="Shipped while away">
      <h2 className="mini-title">Shipped while away</h2>
      <List items={data.shipped.slice(0, MEDIUM_ITEMS)} />
      <More count={data.shipped.length - MEDIUM_ITEMS} />
    </section>
  );
}

export default defineSection<NightShift>({
  use: () => {
    const data = useAwayDetails();
    return { data, relevant: !!data && data.shipped.length > 0 };
  },
  Mini,
  Medium,
  Full: ({ data }) => (
    <section>
      <h2 className="source-title">Shipped</h2>
      <List items={data.shipped} />
    </section>
  ),
});
