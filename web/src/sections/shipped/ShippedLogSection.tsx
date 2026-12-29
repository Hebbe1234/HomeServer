import type { ShippedWeek } from "../../api/shipped";
import { SHIPPED_POLL_MS } from "../../hooks/useShipped";
import { usePolled } from "../../hooks/usePolled";
import { SHIPPED_HREF } from "../../route";
import { defineSection, type ViewProps } from "../types";
import { historyRequest } from "./request";

/** "2026-W52" -> "Week 52, 2026". */
function weekName(week: string): string {
  const [year, number] = week.split("-W");
  return `Week ${Number(number)}, ${year}`;
}

function Weeks({ weeks }: { weeks: ShippedWeek[] }) {
  return weeks.map((w) => (
    <section key={w.week}>
      <h2 className="shipped-title">{weekName(w.week)}</h2>
      {w.items.length === 0 ? (
        <p className="empty">Nothing new that week</p>
      ) : (
        <ul className="shipped-list">
          {w.items.map((item) => (
            <li key={`${item.area}:${item.sentence}`}>
              {item.link ? <a href={item.link}>{item.plain ?? item.sentence}</a> : (item.plain ?? item.sentence)}
            </li>
          ))}
        </ul>
      )}
    </section>
  ));
}

function Mini({ data }: ViewProps<ShippedWeek[]>) {
  const latest = data[0]!;
  const n = latest.items.length;
  return (
    <section className="mini-section" aria-label="Shipped log">
      <h2 className="mini-title">Shipped log</h2>
      <p className="mini-line">{weekName(latest.week)}</p>
      <p className="mini-line">{n === 0 ? "Nothing new that week" : `${n} ${n === 1 ? "area" : "areas"} updated`}</p>
    </section>
  );
}

function Medium({ data }: ViewProps<ShippedWeek[]>) {
  return (
    <section aria-label="Shipped log">
      <h2 className="mini-title">Shipped log</h2>
      <Weeks weeks={data.slice(0, 2)} />
      <p>
        <a href={SHIPPED_HREF}>All weeks</a>
      </p>
    </section>
  );
}

export default defineSection<ShippedWeek[]>({
  use: () => {
    const data = usePolled(historyRequest.load, SHIPPED_POLL_MS);
    return { data, relevant: !!data && data.length > 0 };
  },
  Mini,
  Medium,
  Full: ({ data }) => <Weeks weeks={data} />,
});
