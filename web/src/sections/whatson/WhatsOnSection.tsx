import { useState } from "react";

import { formatAge } from "../../age";
import type { WhatsOn, WhatsOnEvent } from "../../api/whatsOn";
import { FilmNightCard } from "../../components/FilmNightCard";
import { formatDate, isoDate } from "../../format";
import { useFilmNight } from "../../hooks/useFilmNight";
import { usePolled } from "../../hooks/usePolled";
import { useSectionNow } from "../PageData";
import { defineSection, type ViewProps } from "../types";
import { whatsOnRequest } from "./request";
import {
  buildComingUp,
  buildLayout,
  CHIPS,
  type Chip,
  type ComingEntry,
  type DaySection,
  type Entry,
  type MonthSection,
} from "../../whatsOn";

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

const FIRST_MONTHS = 2;

function ComingRow({ entry }: { entry: ComingEntry }) {
  const parts = formatDate(entry.date);
  return (
    <li className="wo-entry">
      <Link url={entry.url}>
        <div className="wo-title">
          {entry.title}
          {entry.free && <span className="wo-seen wo-free">Gratis</span>}
        </div>
        <div className="wo-venue-line">
          <span className="wo-venue">
            {entry.venue}
            {entry.more > 0 && (
              <span className="wo-detail">
                {" "}
                <span>
                  +{entry.more} more {entry.more === 1 ? "date" : "dates"}
                </span>
              </span>
            )}
          </span>
          <span className="wo-time">
            {parts.weekdayShort} {parts.day} · {entry.time}
          </span>
        </div>
      </Link>
    </li>
  );
}

function ComingUp({ months }: { months: MonthSection[] }) {
  const [all, setAll] = useState(false);
  if (months.length === 0) return null;
  return (
    <>
      <h2 className="wo-group">Coming up</h2>
      {(all ? months : months.slice(0, FIRST_MONTHS)).map((m) => {
        const label = `${formatDate(`${m.month}-01`).month} ${m.month.slice(0, 4)}`;
        return (
          <section className="wo-day" aria-label={label} key={m.month}>
            <h3 className="wo-day-title">{label}</h3>
            <ul className="wo-list">
              {m.entries.map((e) => (
                <ComingRow key={`${e.title}-${e.venue}`} entry={e} />
              ))}
            </ul>
          </section>
        );
      })}
      {!all && months.length > FIRST_MONTHS && (
        <button type="button" className="wo-chip wo-more" onClick={() => setAll(true)}>
          Show later months
        </button>
      )}
    </>
  );
}

/** The days, chips and entries without any loading. */
function WhatsOnView({ events, now }: { events: WhatsOnEvent[]; now: Date }) {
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
      <ComingUp months={buildComingUp(events, chip, isoDate(now))} />
    </>
  );
}

const POLL_MS = 30 * 60_000; // programmes change slowly

/** Polls for itself, so only the full view asks for film night ideas. */
function FilmNightNote({ now }: { now: Date }) {
  return <FilmNightCard filmNight={useFilmNight()} now={now} />;
}

/** The next seven days, grouped by day, with kind chips, then later shows. */
function Events({ data, filmNight }: { data: WhatsOn; filmNight?: boolean }) {
  const now = useSectionNow();
  return (
    <>
      {data.as_of && <p className="source-updated">Updated {formatAge(data.as_of, now)} ago</p>}
      {data.stale && (
        <p className="source-stale" role="status">
          This data is out of date.
        </p>
      )}
      {filmNight && <FilmNightNote now={now} />}
      <WhatsOnView events={data.events} now={now} />
    </>
  );
}

function Medium({ data }: ViewProps<WhatsOn>) {
  return <Events data={data} />;
}

function Full({ data }: ViewProps<WhatsOn>) {
  return <Events data={data} filmNight />;
}

function Mini({ data }: ViewProps<WhatsOn>) {
  const now = useSectionNow();
  const layout = buildLayout(data.events, "all", isoDate(now));
  const days = [...layout.weekend, ...layout.rest].sort((a, b) => a.date.localeCompare(b.date));
  const count = days.reduce((n, d) => n + d.entries.length, 0);
  const first = days[0]?.entries[0];
  return (
    <section className="mini-section" aria-label="What's on">
      <h2 className="mini-title">What's on</h2>
      <p className="mini-line">{count === 0 ? "Nothing on in the next 7 days" : `${count} ${count === 1 ? "thing" : "things"} on in the next 7 days`}</p>
      {first && (
        <p className="mini-line">
          Next: {first.title}
          {first.type === "film" ? "" : ` at ${first.venue}`}
        </p>
      )}
      {data.stale && <p className="mini-line quiet-line">Out of date</p>}
    </section>
  );
}

export default defineSection<WhatsOn>({
  use: () => {
    const data = usePolled(whatsOnRequest.load, POLL_MS);
    return { data, relevant: data !== null && data.events.length > 0 };
  },
  Mini,
  Medium,
  Full,
});
