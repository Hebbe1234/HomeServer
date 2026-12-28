import { useEffect, useState } from "react";

import { fetchShippedHistory, type ShippedWeek } from "../api/shipped";
import { SourcePage } from "../components/SourcePage";
import { useNow } from "../hooks/useNow";

/** "2026-W52" -> "Week 52, 2026". */
function weekName(week: string): string {
  const [year, number] = week.split("-W");
  return `Week ${Number(number)}, ${year}`;
}

/** Every finished week of the shipped log, newest first. */
export default function ShippedPage() {
  const now = useNow();
  const [weeks, setWeeks] = useState<ShippedWeek[] | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const ctl = new AbortController();
    fetchShippedHistory(ctl.signal)
      .then(setWeeks)
      .catch(() => {
        if (!ctl.signal.aborted) setFailed(true);
      });
    return () => ctl.abort();
  }, []);

  return (
    <SourcePage label="Shipped log" now={now} error={failed} empty={weeks?.length === 0} emptyText="No finished weeks yet">
      {weeks?.map((w) => (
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
      ))}
    </SourcePage>
  );
}
