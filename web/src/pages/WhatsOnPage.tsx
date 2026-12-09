import { useEffect, useState } from "react";

import { fetchWhatsOn, type WhatsOn, type WhatsOnEvent } from "../api/whatsOn";
import { FilmNightCard } from "../components/FilmNightCard";
import { SourcePage } from "../components/SourcePage";
import { formatDate, isoDate } from "../format";
import { useFilmNight } from "../hooks/useFilmNight";
import { useNow } from "../hooks/useNow";
import {
  buildLayout,
  CHIPS,
  type Chip,
  type DaySection,
  type Entry,
} from "../whatsOn";

function Link({ url, children }: { url: string | null; children: React.ReactNode }) {
  return url ? (
    <a href={url} target="_blank" rel="noopener noreferrer">
      {children}
    </a>
  ) : (
    <>{children}</>
  );
}

function EntryRow({ entry }: { entry: Entry }) {
  if (entry.type === "film") {
    return (
      <li className="wo-entry">
        <div className="wo-title">
          {entry.title}
          {entry.seen && <span className="wo-seen">Seen</span>}
        </div>
        {entry.venues.map((v) => (
          <div className="wo-venue-line" key={v.venue}>
            <span className="wo-venue">{v.venue}</span>
            <span className="wo-times">
              {v.showings.map((s) => (
                <Link key={`${s.time}-${s.url}`} url={s.url}>
                  <span className="wo-time">
                    {s.time}
                    {s.detail && <span className="wo-detail"> {s.detail}</span>}
                  </span>
                </Link>
              ))}
            </span>
          </div>
        ))}
      </li>
    );
  }
  return (
    <li className="wo-entry">
      <Link url={entry.url}>
        <div className="wo-title">
          {entry.title}
          {entry.free && <span className="wo-seen wo-free">Gratis</span>}
        </div>
        <div className="wo-venue-line">
          <span className="wo-venue">{entry.venue}</span>
          <span className="wo-time">{entry.time}</span>
        </div>
      </Link>
    </li>
  );
}

function Day({ day }: { day: DaySection }) {
  const parts = formatDate(day.date);
  return (
    <section className="wo-day" aria-label={`${parts.weekday} ${parts.day} ${parts.month}`}>
      <h3 className="wo-day-title">
        {parts.weekday} {parts.day} {parts.month}
      </h3>
      <ul className="wo-list">
        {day.entries.map((e) => (
          <EntryRow key={`${e.type}-${e.title}-${e.first}`} entry={e} />
        ))}
      </ul>
    </section>
  );
}

/** The days, chips and entries without any loading, so a browser test can render it with fixtures. */
export function WhatsOnView({ events, now }: { events: WhatsOnEvent[]; now: Date }) {
  const [chip, setChip] = useState<Chip>("all");
  const layout = buildLayout(events, chip, isoDate(now));
  const nothing = layout.weekend.length === 0 && layout.rest.length === 0;
  return (
    <>
      <div className="wo-chips" role="group" aria-label="Filter by kind">
        {CHIPS.map((c) => (
          <button key={c.id} type="button" className="wo-chip" aria-pressed={chip === c.id} onClick={() => setChip(c.id)}>
            {c.label}
          </button>
        ))}
      </div>
      {nothing && <p className="empty">Nothing on in the next 7 days</p>}
      {layout.weekend.length > 0 && (
        <>
          <h2 className="wo-group">This weekend</h2>
          {layout.weekend.map((d) => (
            <Day key={d.date} day={d} />
          ))}
        </>
      )}
      {layout.rest.length > 0 && (
        <>
          {layout.weekend.length > 0 && <h2 className="wo-group">Later this week</h2>}
          {layout.rest.map((d) => (
            <Day key={d.date} day={d} />
          ))}
        </>
      )}
    </>
  );
}

/** The What's on source page: the next seven days, grouped by day, with kind chips. */
export default function WhatsOnPage() {
  const now = useNow();
  const filmNight = useFilmNight();
  const [data, setData] = useState<WhatsOn | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const ctl = new AbortController();
    fetchWhatsOn(ctl.signal)
      .then((d) => {
        setData(d);
        setFailed(false);
      })
      .catch(() => {
        if (!ctl.signal.aborted) setFailed(true);
      });
    return () => ctl.abort();
  }, []);

  return (
    <SourcePage
      label="What's on"
      updatedAt={data?.as_of}
      now={now}
      stale={data?.stale}
      error={failed && data === null}
      empty={data !== null && data.events.length === 0}
      emptyText="No events stored yet"
    >
      {data && (
        <>
          <FilmNightCard filmNight={filmNight} now={now} />
          <WhatsOnView events={data.events} now={now} />
        </>
      )}
    </SourcePage>
  );
}
